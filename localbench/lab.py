"""Foreground Lab runner. Keep only measurements and scoring metadata."""
from __future__ import annotations

import hashlib
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import __version__, capacity, endpoints, lab_local, tasks
from .lab_metrics import compare, measurements, summarize
from .lab_models import SERVICES, label, precision, select

SUITES = ("performance", "math", "logic", "code", "long", "vision", "tools", "agent", "custom", "stress")
LIMITS = dict(repeat=(1, 100), context=(1024, 131072), input_tokens=(1, 65536), output_tokens=(1, 8192),
              seed=(0, 2147483647), concurrency=(1, 16), timeout=(1, 86400), warmup=(0, 5))
ERRORS = (OSError, ValueError, RuntimeError, OverflowError, TypeError, KeyError)


def _reason(exc):
    # Endpoint errors are locally constructed. Do not persist response bodies or API headers.
    if isinstance(exc, OSError) and exc.filename:
        return exc.strerror or type(exc).__name__
    return " ".join(str(exc).split())[:240] or type(exc).__name__


def _prompt(target, seed, count):
    """Fit an input (including chat template) when the runtime provides a tokenizer."""
    rng = random.Random(seed)
    words = rng.choices("red blue green sea sky oak leaf sand wind snow moon rain".split(), k=target)
    task = "Write a long story using these words. Continue until the limit."
    if target < 32:
        task = "Continue" if target < 8 else "Write a long story."
    size = max(0, target - (16 if target >= 32 else 5))
    best = None
    low, high = 0, target
    for _ in range(20):
        text = " ".join([*words[:size], task])
        try:
            tokens = count(text) if count else None
        except NotImplementedError:
            tokens = None
        if tokens is None:
            return text, None
        if type(tokens) is not int or tokens < 1:
            raise ValueError("无效的输入分词结果")
        if tokens <= target and (best is None or best[1] < tokens):
            best = (text, tokens)
        if tokens == target:
            break
        if tokens > target:
            high = size - 1
        else:
            low = size + 1
        if low > high:
            break
        proposed = size + target - tokens
        size = proposed if low <= proposed <= high else (low + high) // 2
    if best is None:
        raise ValueError("输入目标过小，无法容纳本机对话模板，请增加 --input-tokens")
    return best


def _demo(model, settings, number):
    rng = random.Random(f"{model}/{settings['seed']}/{number}")
    rate = (54 if model == "demo:a" else 72) * rng.uniform(.95, 1.05)
    first = settings["input_tokens"] / (rate * 24)
    return dict(ttft_s=first, generation_tps=rate, prompt_tokens=settings["input_tokens"],
                completion_tokens=settings["output_tokens"], total_s=first + settings["output_tokens"] / rate,
                generation_source="synthetic", finish_reason="length")


def _sample(call):
    result = measurements(call)
    for key in ("streamed", "truncated", "generation_source"):
        if key in call and call[key] is not None:
            result[key] = call[key]
    return result


def _wave(client, model, settings, repeat, width, cancelled):
    """Prepare prompts first. Begin all requests at one barrier and time the entire wave."""
    prompts = [_prompt(settings["input_tokens"], f"{settings['seed']}/{repeat}/{i}",
                       client.count if client else None) for i in range(width)]
    start = []
    barrier = threading.Barrier(width, action=lambda: start.append(time.monotonic()), timeout=10)

    def request(index):
        prompt, tokens = prompts[index]
        sample = dict(repeat=repeat, slot=index, calls=[], input_tokens=tokens,
                      digest=hashlib.sha256(prompt.encode()).hexdigest())
        barrier.wait()
        try:
            if cancelled.is_set():
                raise InterruptedError("用户停止")
            if client:
                call = client.chat([dict(role="user", content=prompt)], max_tokens=settings["output_tokens"],
                                   seed=settings["seed"])
                if not call.get("text") and not call.get("completion_tokens"):
                    raise RuntimeError("未收到生成内容")
            else:
                call = _demo(model, settings, (repeat, index))
            if call.get("truncated") is True:
                raise RuntimeError("输入已截断")
            sample.update(status="ok", calls=[_sample(call)])
        except ERRORS as exc:
            sample.update(status="error", reason=_reason(exc))
        return sample

    if width == 1:
        samples = [request(0)]
    else:
        with ThreadPoolExecutor(max_workers=width) as pool:
            samples = list(pool.map(request, range(width)))
    elapsed = time.monotonic() - start[0]
    success = [s["calls"][0] for s in samples if s["status"] == "ok"]
    if not client and success:
        elapsed = max(c["total_s"] for c in success) * width ** .6
    wave = dict(repeat=repeat, wall_s=elapsed, successful=len(success), requested=width)
    if elapsed > 0:
        wave["requests_s"] = len(success) / elapsed
        if success and all("completion_tokens" in c for c in success):
            wave["throughput_tps"] = sum(c["completion_tokens"] for c in success) / elapsed
    return samples, wave


def _grade(case, client, settings, repeat):
    item = dict(repeat=repeat, id=case["id"], digest=case["digest"], calls=[])
    try:
        if client:
            result = tasks.evaluate(case, client.chat, max_tokens=settings["output_tokens"], seed=settings["seed"])
        else:
            result = tasks.demo(case)
        item.update(status=result["status"], reason=result["reason"], details=result["details"],
                    calls=[_sample(c) for c in result["calls"]])
    except ERRORS as exc:
        item.update(status="error", reason=_reason(exc))
    return item


def _validate(args):
    for k, (low, high) in LIMITS.items():
        if not low <= getattr(args, k) <= high:
            raise ValueError(f"--{k.replace('_', '-')} 必须在 {low} 至 {high} 之间")
    if args.output_tokens >= args.context or ({"performance", "stress"} & set(args.suite)
                                               and args.input_tokens + args.output_tokens > args.context):
        raise ValueError("输入和输出超出上下文预算")
    if args.backend in ("ollama", "mlx") and set(args.suite) & {"tools", "agent", "stress"}:
        raise ValueError("受管 MLX 与 Ollama 仅支持串行文本评测，其他任务请选择兼容服务")
    if args.backend not in (*SERVICES, "demo") and "vision" in args.suite:
        raise ValueError("视觉任务请连接已配置视觉模型的本机服务")
    if bool(args.dataset) != ("custom" in args.suite):
        raise ValueError("--suite custom 与 --dataset 必须一起使用")
    if "long" in args.suite and args.output_tokens > 256:
        raise ValueError("长文评测的固定输出预留为 256，请降低输出上限")
    if "stress" not in args.suite:
        args.concurrency = 1


class Runner:
    def __init__(self, args, emit, save):
        _validate(args)
        self.args, self.emit, self.save = args, emit, save
        self.cancelled = threading.Event()
        self.client = None
        self.models = select(args.backend, args.model, args.url, args.quant_sweep)
        self.suites = list(dict.fromkeys(args.suite))
        self.cases = {suite: tasks.build(suite, seed=args.seed, context=args.context, dataset=args.dataset)
                      for suite in self.suites if suite not in ("performance", "stress", "long")}
        if any(t.get("images") for t in self.cases.get("custom", [])) and args.backend not in (*SERVICES, "demo"):
            raise ValueError("图片题集需要本机视觉服务")
        device = capacity.device()
        self.settings = {key: getattr(args, key) for key in LIMITS}
        self.report = dict(run=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(),
                           backend=args.backend, synthetic=args.backend == "demo", version=__version__,
                           device={k: device.get(k) for k in ("chip", "physical", "os")},
                           settings=self.settings, suites=self.suites, quant_sweep=args.quant_sweep,
                           models=[label(args.backend, m) for m in self.models], rows=[], status="running")
        self.total = len(self.models) * len(self.suites) * args.repeat
        self.done = 0

    def interrupt(self, kind, reason):
        if not self.cancelled.is_set():
            self.cancelled.set()
            if self.client:
                # A signal can interrupt the main thread inside the client's lock.
                threading.Thread(target=self.client.cancel, daemon=True).start()

    def _event(self, event="lab_progress", **kwargs):
        self.emit(dict(event=event, run=self.report["run"], completed=self.done, total=self.total, **kwargs))

    def _run_suite(self, row):
        args, client = self.args, self.client
        suite = row["suite"]
        cases = self.cases.get(suite)
        if suite == "long":
            cases = tasks.build("long", seed=args.seed, context=args.context, count=client.count if client else None)
        width = args.concurrency if suite == "stress" else 1
        if cases is None:
            row["waves"] = []
            for i in range(args.warmup):
                if self.cancelled.is_set():
                    return
                samples, _ = _wave(client, row["model"], self.settings, -i-1, width, self.cancelled)
                if any(s["status"] == "error" for s in samples):
                    raise RuntimeError("预热失败 · " + next(s["reason"] for s in samples if s["status"] == "error"))
        for i in range(1, args.repeat + 1):
            if self.cancelled.is_set():
                break
            if cases is None:
                samples, wave = _wave(client, row["model"], self.settings, i, width, self.cancelled)
                row["waves"].append(wave)
                row["samples"].extend(samples)
            else:
                for case in cases:
                    if self.cancelled.is_set():
                        break
                    sample = _grade(case, client, self.settings, i)
                    row["samples"].append(sample)
                    if sample["status"] == "error" and isinstance(client, lab_local.Client):
                        raise RuntimeError(sample["reason"])
            if not self.cancelled.is_set():
                self.done += 1
                self._event(model=row["model"], suite=suite)
        row["workload"] = hashlib.sha256("".join(s["digest"] for s in row["samples"]).encode()).hexdigest()

    def _finish_row(self, row):
        summarize(row)
        compare(self.report["rows"], row)
        self.report["rows"].append(row)
        self.save(self.report)
        self._event(model=row["model"], suite=row["suite"], status=row["status"], reason=row.get("reason"))

    def _model(self, model):
        args = self.args
        name = label(args.backend, model)
        identity = dict(model=name, backend=args.backend)
        try:
            if args.backend != "demo":
                client = lab_local.Client if args.backend in ("mlx", "ollama") else endpoints.Client
                self.client = client(args.backend, model, url=args.url, context=args.context,
                                     concurrency=args.concurrency, timeout=args.timeout)
                self.client.__enter__()
                identity = dict(self.client.identity, model=name)
        except ERRORS as exc:
            for suite in self.suites:
                self.done += args.repeat
                self._finish_row(dict(model=name, suite=suite, identity=identity, samples=[],
                                      status="failed", reason=_reason(exc)))
            return
        try:
            for suite in self.suites:
                if self.cancelled.is_set():
                    break
                row = dict(model=name, suite=suite, status="complete", samples=[], identity=identity,
                           precision_hint=precision(name))
                self._event(model=name, suite=suite, status="running")
                before = self.done
                try:
                    self._run_suite(row)
                except ERRORS as exc:
                    row.update(status="partial" if row["samples"] else "failed", reason=_reason(exc))
                if self.cancelled.is_set():
                    row.update(status="stopped", reason="用户停止")
                else:
                    self.done = before + args.repeat
                self._finish_row(row)
        finally:
            if self.client is not None:
                self.client.__exit__(None, None, None)
                self.client = None

    def run(self):
        report = self.report
        self.save(report)
        self._event("lab_start", status="running")
        try:
            for model in self.models:
                if self.cancelled.is_set():
                    break
                self._model(model)
            states = {row["status"] for row in report["rows"]}
            report["status"] = ("stopped" if self.cancelled.is_set() else
                                "complete" if states == {"complete"} else
                                "failed" if states == {"failed"} else "partial")
        except ERRORS as exc:
            report.update(status="failed", reason=_reason(exc))
        self.save(report)
        self._event("session_end", status=report["status"], reason=report.get("reason"))
        return report
