"""Foreground Lab runner. Keep only measurements and scoring metadata."""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, capacity, endpoints, lab_local, tasks
from .lab_metrics import compare, curves, measurements, soak_window, summarize
from .lab_models import SERVICES, label, precision
from .lab_plan import BASE_SUITES as BASE_SUITES, LIMITS as LIMITS, SUITES as SUITES, Job, plan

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
    target = settings["input_tokens"]
    if client and settings.get("contexts") and client.backend in SERVICES and client.backend != "llama.cpp":
        # Fit conservatively when the service cannot count the chat template.
        target = max(1, int(target * .9))
    prompts = [_prompt(target, f"{settings['seed']}/{repeat}/{i}",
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


class ReleaseFailure(RuntimeError):
    """An unconfirmed release must stop the entire queue."""


def _digest(items):
    h = hashlib.sha256()
    for value in items:
        h.update(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
        h.update(b"\n")
    return h.hexdigest()


def _grade(case, client, settings, repeat, pending):
    item = dict(repeat=repeat, id=case["id"], digest=case["digest"], calls=[])
    try:
        if client:
            result = tasks.evaluate(case, client.chat, max_tokens=settings["output_tokens"], seed=settings["seed"])
        else:
            result = tasks.demo(case)
        item.update(status=result["status"], reason=result["reason"], details=result["details"],
                    calls=[_sample(c) for c in result["calls"]])
        if client and result["reason"] == "code_judge_required" and pending is not None:
            pending.append((item, case, result["calls"][-1]["text"]))
    except ERRORS as exc:
        item.update(status="error", reason=_reason(exc))
    return item


class Runner:
    def __init__(self, args, emit, save, *, previous=None, frozen=None, register=None):
        self.args, self.emit, self.save = args, emit, save
        self.cancelled = threading.Event()
        self.client = None
        self.register = register
        self.jobs = [Job(**entry) for entry in frozen["jobs"]] if frozen else plan(args)
        self.suites = list(dict.fromkeys(args.suite))
        self.custom = None
        if "custom" in self.suites:
            self.custom = tasks.Dataset(args.dataset, args.format, args.limit)
            if not self.custom:
                raise ValueError("没有可用的题目")
            if self.custom.has_images and any(
                    j.backend not in (*SERVICES, "demo") for j in self.jobs):
                raise ValueError("图片题集需要本机视觉服务")
        self.dataset_digest = _digest(self.custom.digests if self.custom else [])
        if frozen and (frozen["version"] != __version__ or frozen["dataset"] != self.dataset_digest):
            raise ValueError("版本、题库或本地图片已变化，请新建评测")
        if args.judge_image and args.backend != "demo":
            from . import judge
            judge.check(args.judge_image)
        device = capacity.device()
        self.settings = {key: getattr(args, key) for key in LIMITS}
        self.settings.update(limit=args.limit, format=args.format, contexts=args.contexts,
                             concurrencies=args.concurrencies, kv_types=args.kv_types,
                             speculative=bool(args.draft), cross_runtime=bool(args.peer or args.auto_runtime))
        self.report = previous or dict(
            run=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(),
            backend=args.backend, synthetic=args.backend == "demo", version=__version__,
            device={k: device.get(k) for k in ("chip", "physical", "os")},
            settings=self.settings, suites=self.suites, quant_sweep=args.quant_sweep,
            models=[j.display for j in self.jobs], rows=[], curves=[], status="running")
        if previous:
            if not previous["synthetic"] and any(previous["device"].get(k) != device.get(k)
                                                  for k in ("chip", "physical")):
                raise ValueError("运行设备已改变，请重新开始")
            # The checkpoint unit is one whole suite. Discard an interrupted
            # measurement instead of merging warm/cold runs across processes.
            self.report["rows"] = [r for r in previous["rows"] if r["status"] == "complete"]
            self.report.update(status="running", curves=[], resumed=datetime.now(timezone.utc).isoformat())
            self.report.pop("reason", None)
        self.completed = {(r["model"], r["suite"]) for r in self.report["rows"]}
        self.total = sum(len(j.suites) for j in self.jobs) * args.repeat
        self.done = len(self.completed) * args.repeat

    def checkpoint(self):
        # Private SQLite data only. No prompts, generated source, replies or API keys.
        options = {k: str(v) if isinstance(v, Path) else v for k, v in vars(self.args).items()
                   if k not in ("json", "out", "command")}
        if self.args.dataset:
            options["dataset"] = str(Path(self.args.dataset).expanduser().absolute())
        return dict(version=__version__, dataset=self.dataset_digest, args=options,
                    jobs=[j.private() for j in self.jobs])

    def interrupt(self, kind, reason):
        if not self.cancelled.is_set():
            self.cancelled.set()
            if self.client:
                threading.Thread(target=self.client.cancel, daemon=True).start()

    def _event(self, event="lab_progress", **kwargs):
        self.emit(dict(event=event, run=self.report["run"], completed=self.done, total=self.total, **kwargs))

    def _close(self):
        if self.client:
            active, self.client = self.client, None
            try:
                active.__exit__(None, None, None)
            except ERRORS as exc:
                raise ReleaseFailure(_reason(exc)) from exc

    def _open(self, job):
        if self.client or job.backend == "demo":
            return
        client_class = lab_local.Client if job.backend in ("mlx", "ollama") else endpoints.Client
        options = dict(url=job.url, context=job.context, concurrency=job.concurrency, timeout=self.args.timeout)
        if job.backend == "gguf":
            options.update(kv_type=job.kv_type, draft=job.draft)
        if job.anonymous and job.backend in SERVICES:
            options["anonymous"] = True
        self.client = client_class(job.backend, job.model, **options)
        try:
            self.client.__enter__()
        except BaseException:
            self.client = None  # Both adapters clean up their own failed entry.
            raise
        for row in self.report["rows"]:
            if row["model"] == job.display:
                old = row["identity"]
                if any(old.get(k) and old[k] != self.client.identity.get(k)
                       for k in ("digest", "draft_digest", "manifest_digest", "template", "tokenizer")):
                    self._close()
                    raise RuntimeError("恢复时检测到模型身份变化，请重新创建测试")

    def _startup(self, row, job, settings, repeat):
        # Separate a fresh process start (including preflight) from the first
        # request, then replay the identical text in that same loaded process.
        self._close()
        prompt, _ = _prompt(job.input_tokens, f"{self.args.seed}/{repeat}", None)
        started = time.monotonic()
        self._open(job)
        load = time.monotonic() - started
        try:
            if self.client:
                row["identity"] = dict(self.client.identity, model=label(job.backend, job.model))
                def call():
                    return self.client.chat([dict(role="user", content=prompt)], max_tokens=self.args.output_tokens,
                                            seed=self.args.seed)
                cold, warm = call(), call()
            else:
                cold = _demo(job.model, settings, repeat)
                warm = _demo(job.model, settings, repeat)
                load = 1.6
            extra = dict(load_s=load, cold_s=load + cold["total_s"], warm_s=warm["total_s"])
            if cold.get("ttft_s") is not None:
                extra["cold_ttft_s"] = load + cold["ttft_s"]
            if warm.get("ttft_s") is not None:
                extra["warm_ttft_s"] = warm["ttft_s"]
            row["samples"].append(dict(repeat=repeat, status="ok", digest=_digest([prompt]),
                                       calls=[dict(_sample(cold), **extra), _sample(warm)]))
        finally:
            self._close()

    def _soak(self, row, job, settings, repeat):
        duration = self.args.duration
        started = time.monotonic()
        elapsed = 0
        samples = []
        timeline = row.setdefault("timeline", [])
        while elapsed < duration and not self.cancelled.is_set():
            number = repeat * 1_000_000 + len(samples)
            requests, _ = _wave(self.client, job.model, settings, number, 1, self.cancelled)
            sample = requests[0]
            sample["repeat"] = repeat
            samples.append(sample)
            row["samples"].append(sample)
            if sample["status"] != "ok":
                break
            call = sample["calls"][0]
            if self.client:
                elapsed = time.monotonic() - started
            else:
                elapsed += max(.01, call["total_s"], duration / 240)
            timeline.append(dict(repeat=repeat, elapsed_s=elapsed, generation_tps=call.get("generation_tps"),
                                 total_s=call.get("total_s")))
            if len(samples) >= 100000 and elapsed < duration:
                raise RuntimeError("持续测试达到单轮样本上限，请缩短时长")
        row.setdefault("windows", []).append(soak_window(samples, elapsed, repeat))

    def _iteration(self, row, job, settings, repeat, pending):
        args, suite = self.args, row["suite"]
        if suite == "startup":
            self._startup(row, job, settings, repeat)
        elif suite == "soak":
            self._soak(row, job, settings, repeat)
        elif suite in ("performance", "stress"):
            width = job.concurrency if suite == "stress" else 1
            samples, wave = _wave(self.client, job.model, settings, repeat, width, self.cancelled)
            row["samples"].extend(samples)
            row["waves"].append(wave)
        elif suite in ("embedding", "reranker"):
            from . import experiments
            grade = experiments.evaluate(suite, self.client, seed=args.seed)
            row["samples"].append(dict(repeat=repeat, status=grade["status"], reason=grade["reason"],
                                       digest=experiments.digest(suite, seed=args.seed), details=grade["details"],
                                       calls=[_sample(c) for c in grade["calls"]]))
        else:
            count = self.client.count if self.client and suite == "long" else None
            cases = self.custom if suite == "custom" else tasks.iter_cases(
                suite, seed=args.seed, context=job.context, count=count, limit=args.limit)
            for i, case in enumerate(cases, 1):
                if self.cancelled.is_set():
                    break
                sample = _grade(case, self.client, settings, repeat, pending)
                row["samples"].append(sample)
                if sample["status"] == "error" and isinstance(self.client, lab_local.Client):
                    raise RuntimeError(sample["reason"])
                if i % 10 == 0:
                    self._event(model=job.display, suite=suite, cases=i, round=repeat)

    def _measure(self, row, job):
        args, suite = self.args, row["suite"]
        settings = dict(self.settings, context=job.context, input_tokens=job.input_tokens,
                        concurrency=job.concurrency)
        if suite != "startup":
            self._open(job)
        if self.client:
            row["identity"] = dict(self.client.identity, model=label(job.backend, job.model))
        if suite in ("performance", "stress", "soak"):
            row["waves"] = []
            width = job.concurrency if suite == "stress" else 1
            for i in range(args.warmup):
                if self.cancelled.is_set():
                    return
                samples, _ = _wave(self.client, job.model, settings, -i-1, width, self.cancelled)
                if any(s["status"] == "error" for s in samples):
                    raise RuntimeError("预热失败 · " + next(s["reason"] for s in samples if s["status"] == "error"))
        pending = [] if args.judge_image else None
        monitor = None
        if job.backend != "demo":
            from . import telemetry
            monitor = telemetry.Monitor(emit=lambda s: self._event(
                "lab_telemetry", model=job.display, suite=suite, sample=s))
            monitor.start()
        try:
            for i in range(1, args.repeat + 1):
                if self.cancelled.is_set():
                    break
                self._iteration(row, job, settings, i, pending)
                if not self.cancelled.is_set():
                    self.done += 1
                    self._event(model=job.display, suite=suite)
        finally:
            if monitor:
                monitor.stop()
                calls = [c for s in row["samples"] for c in s["calls"]]
                complete = (calls and not self.cancelled.is_set() and
                            all(c.get("completion_tokens") is not None for c in calls) and
                            all(s["status"] != "error" for s in row["samples"]))
                tokens = sum(c["completion_tokens"] for c in calls) if complete else None
                row["telemetry"] = monitor.summary(completion_tokens=tokens)
        if self.client:
            row["identity"] = dict(self.client.identity, model=label(job.backend, job.model))
        if job.backend == "gguf":
            identity = row["identity"]
            if ((job.kv_type and identity.get("kv_active") != job.kv_type)
                    or (job.draft and identity.get("draft_active") is not True)):
                row.update(status="partial", reason="无法核实请求的 KV 或推测解码配置已生效")
        if pending and not self.cancelled.is_set():
            self._close()
            for item, case, text in pending:
                if self.cancelled.is_set():
                    break
                grade = tasks.judge_code(case, text, args.judge_image, self.register)
                if not grade.get("released"):
                    raise ReleaseFailure("未确认判题容器释放，已停止队列")
                self.register(None)
                item.update(status=grade["status"], reason=grade["reason"], details=grade["details"])
        row["workload"] = _digest(s["digest"] for s in row["samples"])

    def _run_job(self, job):
        try:
            for suite in job.suites:
                if self.cancelled.is_set():
                    return
                if (job.display, suite) in self.completed:
                    continue
                name = label(job.backend, job.model)
                row = dict(model=job.display, suite=suite, status="complete", samples=[],
                           identity=dict(backend=job.backend, model=name), variant=job.variant(),
                           precision_hint=precision(name))
                self._event(model=job.display, suite=suite, status="running")
                before = self.done
                try:
                    self._measure(row, job)
                except ReleaseFailure:
                    raise
                except ERRORS as exc:
                    row.update(status="partial" if row["samples"] else "failed", reason=_reason(exc))
                    self._close()
                if self.cancelled.is_set():
                    row.update(status="stopped", reason="用户停止")
                else:
                    self.done = before + self.args.repeat
                summarize(row)
                compare(self.report["rows"], row)
                self.report["rows"].append(row)
                self.save(self.report)
                self._event(model=job.display, suite=suite, status=row["status"], reason=row.get("reason"))
        finally:
            self._close()

    def run(self):
        report = self.report
        self.save(report)
        self._event("lab_start", status="running")
        try:
            for job in self.jobs:
                if self.cancelled.is_set():
                    break
                self._run_job(job)
            # Keep primary order and recalculate baselines after a resumed row
            # is inserted ahead of results that had already been committed.
            by_key = {(r["model"], r["suite"]): r for r in report["rows"]}
            ordered = []
            for j in self.jobs:
                for suite in j.suites:
                    item = by_key.get((j.display, suite))
                    if item:
                        item.pop("comparison", None)
                        compare(ordered, item)
                        ordered.append(item)
            report["rows"] = ordered
            states = {row["status"] for row in report["rows"]}
            report["status"] = ("stopped" if self.cancelled.is_set() else
                                "complete" if states == {"complete"} else
                                "failed" if states == {"failed"} else "partial")
        except ReleaseFailure as exc:
            report.update(status="failed", reason=_reason(exc), release_unconfirmed=True)
        except ERRORS as exc:
            report.update(status="failed", reason=_reason(exc))
        report["curves"] = curves(report)
        self.save(report)
        self._event("session_end", status=report["status"], reason=report.get("reason"))
        return report
