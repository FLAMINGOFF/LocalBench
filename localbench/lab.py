"""Foreground Lab runner. Keep only measurements and scoring metadata."""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, capacity, endpoints, lab_controls, lab_evidence, lab_local, tasks, telemetry
from .lab_metrics import compare, curves, measurements, quality_controls, soak_window, summarize
from .lab_models import SERVICES, label, precision
from .lab_plan import BASE_SUITES as BASE_SUITES, LIMITS as LIMITS, SUITES as SUITES, Job, plan

ERRORS = (OSError, ValueError, RuntimeError, OverflowError, TypeError, KeyError)


def _reason(exc):
    # Endpoint errors are locally constructed. Do not persist response bodies or API headers.
    if isinstance(exc, OSError) and exc.filename:
        return exc.strerror or type(exc).__name__
    return " ".join(str(exc).split())[:240] or type(exc).__name__


def _prompt(target, seed, count, instruction=None):
    """Fit an input (including chat template) when the runtime provides a tokenizer."""
    rng = random.Random(seed)
    words = rng.choices("red blue green sea sky oak leaf sand wind snow moon rain".split(), k=target)
    task = "Write a long story using these words. Continue until the limit."
    if target < 32:
        task = "Continue" if target < 8 else "Write a long story."
    task = instruction or task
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
                generation_source="synthetic", input_tps=rate * 24, finish_reason="length")


def _sample(call):
    result = measurements(call)
    for key in ("streamed", "truncated", "generation_source"):
        if key in call and call[key] is not None:
            result[key] = call[key]
    return result


def _checked(call, expected=None):
    if not call.get("text") and not call.get("completion_tokens"):
        raise RuntimeError("未收到生成内容")
    if call.get("truncated") is True or (
            expected and call.get("prompt_tokens") is not None and call["prompt_tokens"] < expected):
        raise RuntimeError("输入已截断或后端输入计数与模板不符")
    return call


_MIXED = (
    ("chat", 0.25, 0.25, "Suggest a short name for this collection."),
    ("summary", 1, 0.35, "Summarize the recurring themes in these words."),
    ("code", 0.5, 0.7, "Write Python code to count the frequency of these words."),
    ("creative", 0.65, 1, "Write a story using these words. Continue until the limit."),
)


def _wave(client, model, settings, repeat, width, cancelled, *, residents=None):
    """Fit inputs before starting the clock. Mixed users have deterministic arrival offsets."""
    mixed = settings.get("suite") == "mixed"
    prompts = []
    for i in range(width):
        peer, name = residents[i] if residents else (client, model)
        options = settings.copy()
        task = profile = None
        if mixed:
            profile, ratio, output, task = _MIXED[(i + repeat - 1) % len(_MIXED)]
            options["input_tokens"] = max(min(128, settings["input_tokens"]), int(settings["input_tokens"] * ratio))
            options["output_tokens"] = max(1, int(settings["output_tokens"] * output))
        target = options["input_tokens"]
        if peer and settings.get("contexts") and peer.backend in SERVICES and peer.backend != "llama.cpp":
            target = max(1, int(target * .9))
        prompt, tokens = _prompt(target, f"{settings['seed']}/{repeat}/{i}", peer.count if peer else None, task)
        prompts.append((peer, name, options, profile, prompt, tokens))
    start = []
    barrier = threading.Barrier(width, action=lambda: start.append(time.monotonic()), timeout=10)

    def request(index):
        peer, name, options, profile, prompt, tokens = prompts[index]
        sample = dict(repeat=repeat, slot=index, calls=[], input_tokens=tokens,
                      digest=hashlib.sha256(prompt.encode()).hexdigest())
        if residents:
            sample["model"] = name
        barrier.wait()
        try:
            if mixed:
                sample.update(profile=profile, arrival_s=index * .025)
                if peer:
                    cancelled.wait(sample["arrival_s"])
            if cancelled.is_set():
                raise InterruptedError("用户停止")
            if peer:
                call = peer.chat([dict(role="user", content=prompt)], max_tokens=options["output_tokens"],
                                 seed=options["seed"])
                if width == 1 and options.get("monitor"):
                    call.update(options["monitor"].phase_power(call))
            else:
                call = _demo(name, options, (repeat, index))
            sample.update(status="ok", calls=[_sample(_checked(call, tokens))])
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
    if client and width == 1 and success and client.backend == "gguf":
        success[0].update(client.observe_kv(success[0].get("prompt_tokens")))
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


def _consensus(case, result, judges, seed):
    """For subjective grading, require a majority of all configured judges."""
    from . import task_quality

    votes = []
    for judge in judges:
        independent = dict(result, details={})
        review = task_quality.review(case, independent, judge.chat, seed, tasks._parse)
        vote = review["details"]
        if "judge_status" not in vote:
            return
        votes.append(vote)
    valid = [v["judge_score"] for v in votes if "judge_score" in v]
    passed = sum(v.get("judge_passed") is True for v in votes)
    failed = sum(v.get("judge_passed") is False for v in votes)
    status = "pass" if passed * 2 > len(votes) else "fail" if failed * 2 > len(votes) else "unverified"
    result["details"].update(judge_status=status, judge_votes=votes, judge_responded=len(valid))
    if valid:
        result["details"]["judge_score"] = sum(valid) / len(valid)
    if status != "unverified":
        result["details"]["judge_passed"] = status == "pass"
    if case["rubric"] == "local_judge":
        result.update(status=status, passed=status == "pass", reason="judge_consensus" if status != "unverified"
                      else "judge_no_majority")


def _grade(case, client, settings, repeat, pending, judges=(), export=None, record=None):
    seed = (settings["seed"] + (repeat - 1 if settings.get("pass_k") else 0)) % (1 << 31)
    item = dict(repeat=repeat, seed=seed, id=case["id"], digest=case["digest"], calls=[], details={})
    answer, tool_calls = "", []
    try:
        if client:
            result = tasks.evaluate(case, client.chat, max_tokens=settings["output_tokens"], seed=seed,
                                    judge_chat=judges[0].chat if len(judges) == 1 else None)
            if len(judges) > 1 and "probe" not in case:
                _consensus(case, result, judges, seed)
        else:
            result = tasks.demo(case)
        if case.get("format") == "swe-bench-verified":
            result.update(status="unverified", passed=False, reason="swe_harness_required")
        item.update(status=result["status"], reason=result["reason"], details=result["details"],
                    calls=[_sample(c) for c in result["calls"]])
        fields = ("language", "difficulty", "pair", "family", "source_type", "difficulty_basis", "protocol")
        item["details"].update({k: case[k] for k in fields if type(case.get(k)) in (str, int, float)})
        if export:
            export(case, result["calls"][0])
        if result["calls"]:
            answer = result["calls"][-1].get("text") or ""
            if record:
                tool_calls = [tool for call in result["calls"] for tool in call.get("tool_calls") or []]
        if client and result["reason"] == "code_judge_required" and pending is not None:
            pending.append((item, case, answer))
            return item
    except ERRORS as exc:
        item.update(status="error", reason=_reason(exc))
    if record:
        record(case, dict(item, _tool_calls=tool_calls), answer)
    return item


def _prefix(client, job, settings, repeat):
    """Only explicit prefix probes enable prompt reuse on the private GGUF slot."""
    prompt, _ = _prompt(settings["input_tokens"], f"{settings['seed']}/{repeat}", client.count if client else None)
    # Replace just the final instruction's last character, keeping a common prefix.
    prompts = [prompt[:-1] + suffix for suffix in (".", "?")]
    readings = []
    if client:
        client.prefix_cache = True
    try:
        for index, text in enumerate(prompts):
            if client:
                try:
                    expected = client.count(text)
                except NotImplementedError:
                    expected = None
                call = _checked(client.chat([dict(role="user", content=text)], max_tokens=settings["output_tokens"],
                                            seed=settings["seed"]), expected)
            else:
                call = _demo(job.model, settings, (repeat, index))
                call["cache_hits"] = max(0, settings["input_tokens"] - 4) if index else 0
            readings.append(_sample(call))
    finally:
        if client:
            client.prefix_cache = False
    cold, warm = readings
    hits, tokens = warm.get("cache_hits"), warm.get("prompt_tokens")
    valid = hits is not None and tokens and 0 <= hits <= tokens
    if valid:
        warm["prefix_hit_fraction"] = hits / tokens
    if all("ttft_s" in c for c in readings):
        cold["prefix_first_s"], warm["prefix_replay_s"] = cold["ttft_s"], warm["ttft_s"]
    return dict(repeat=repeat, status="ok" if valid else "unverified", digest=_digest(prompts),
                reason="cache_counter" if valid else "missing_cache_evidence", calls=readings)


def _conversation(client, job, settings, repeat):
    prompt, expected = _prompt(settings["input_tokens"], f"{settings['seed']}/{repeat}", client.count if client else None)
    follow = "Continue that story with one new event."
    messages = [dict(role="user", content=prompt)]
    readings = []
    for turn in ("first", "continued"):
        if client:
            call = _checked(client.chat(messages.copy(), max_tokens=settings["output_tokens"],
                                        seed=settings["seed"]), expected if turn == "first" else None)
            if turn == "first" and not (call.get("text") or "").strip():
                raise RuntimeError("No first-turn text to continue")
        else:
            call = _demo(job.model, settings, (repeat, turn))
        record = _sample(call)
        for key in ("ttft_s", "total_s", "generation_tps"):
            if key in record:
                record[turn + "_turn_" + key] = record[key]
        readings.append(record)
        if turn == "first":
            messages.extend([dict(role="assistant", content=call.get("text", "")),
                             dict(role="user", content=follow)])
    return dict(repeat=repeat, status="ok", digest=_digest(messages), calls=readings)


class Runner:
    def __init__(self, args, emit, save, *, previous=None, frozen=None, register=None, home=None):
        if frozen and frozen.get("version") != __version__:
            raise ValueError("版本已变化，请新建评测")
        self.args, self.emit, self.save = args, emit, save
        self.cancelled = threading.Event()
        self.client = None
        self.power_baseline = None
        self.extras = []
        self.judges = []
        self.home, self.reviews = home, None
        self.control = lab_controls.Control(args.control_file)
        self.filters = dict(language=args.task_language, difficulty=args.difficulty)
        self.sampling = dict(temperature=args.temperature, top_p=args.top_p, top_k=args.top_k, think=args.think)
        self.register = register
        self.jobs = [Job(**entry) for entry in frozen["jobs"]] if frozen else plan(args)
        self.suites = list(dict.fromkeys(args.suite))
        self.row_numbers = {key: i for i, key in enumerate((j.display, s) for j in self.jobs for s in j.suites)}
        self.custom = None
        if "custom" in self.suites:
            self.custom = tasks.Dataset(args.dataset, args.format, args.limit, **self.filters)
            if not self.custom:
                raise ValueError("没有可用的题目")
            if getattr(self.custom, "has_tools", False) and any(j.backend in ("mlx", "ollama") for j in self.jobs):
                raise ValueError("调用工具需要支持工具的本机服务或受管 GGUF")
            if (self.custom.has_images or self.custom.has_audio or self.custom.has_history) and any(
                    j.backend not in (*SERVICES, "demo") for j in self.jobs):
                raise ValueError("媒体或多轮题集需要兼容的本机服务")
        self.dataset_digest = _digest(self.custom.digests if self.custom else [])
        if frozen and (frozen["version"] != __version__ or frozen["dataset"] != self.dataset_digest):
            raise ValueError("版本、题库或本地图片已变化，请新建评测")
        if args.judge_image and args.backend != "demo":
            from . import judge
            judge.check(args.judge_image)
        device = capacity.device()
        self.settings = {key: getattr(args, key) for key in LIMITS}
        self.settings.update(**self.sampling, input_sizes=args.input_sizes, output_sizes=args.output_sizes,
                             pass_k=args.pass_k, judge_peers=args.judge_peer, power_source=args.power_source,
                             peak_gbps=args.peak_gbps, peak_tflops=args.peak_tflops, batches=args.batches, task_language=args.task_language,
                             difficulty=args.difficulty, judge_model=args.judge_model, limit=args.limit, format=args.format, contexts=args.contexts,
                             concurrencies=args.concurrencies, auto_concurrency=args.auto_concurrency, kv_types=args.kv_types,
                             speculative=bool(args.draft), cross_runtime=bool(args.peer or args.auto_runtime))
        self.report = previous or dict(
            run=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(),
            backend=args.backend, synthetic=args.backend == "demo", version=__version__,
            device={k: device.get(k) for k in ("chip", "physical", "os")},
            settings=self.settings, suites=self.suites, quant_sweep=args.quant_sweep,
            models=[j.display for j in self.jobs], rows=[], curves=[], status="running")
        self.predictions = self.export = None
        if getattr(args, "swe_predictions", None) is not None:
            from .swe import Predictions
            if (frozen or args.backend == "demo" or args.format != "swe-bench-verified" or
                    self.suites != ["custom"] or len(self.jobs) != 1 or args.repeat != 1):
                raise ValueError("--swe-predictions requires one real model, --suite custom "
                                 "--format swe-bench-verified --repeat 1")
            self.predictions = Predictions(args.swe_predictions, self.report["run"], self.custom)
        self.selected = None
        if previous:
            if not previous["synthetic"] and any(previous["device"].get(k) != device.get(k)
                                                  for k in ("chip", "physical")):
                raise ValueError("运行设备已改变，请重新开始")
            # The checkpoint unit is one whole suite. Discard an interrupted
            # measurement instead of merging warm/cold runs across processes.
            raw = getattr(args, "retry_rows", None)
            if raw is not None:
                indices = [piece.strip() for piece in raw.split(",")]
                if not all(i.isdecimal() and int(i) < len(previous["rows"]) for i in indices):
                    raise ValueError("--retry-rows 需要有效行号，从 0 开始")
                chosen = [previous["rows"][int(i)] for i in indices]
                if any(r["status"] == "complete" for r in chosen):
                    raise ValueError("仅可重试失败或未完成的行")
                self.selected = {(r["model"], r["suite"]) for r in chosen}
                self.report["rows"] = [r for r in previous["rows"] if (r["model"], r["suite"]) not in self.selected]
            else:
                self.report["rows"] = [r for r in previous["rows"] if r["status"] == "complete"]
            self.report.update(status="running", curves=[], resumed=datetime.now(timezone.utc).isoformat())
            self.report.pop("reason", None)
        self.completed = {(r["model"], r["suite"]) for r in self.report["rows"]}
        self.total = sum(len(j.suites) for j in self.jobs) * args.repeat
        self.done = len(self.completed) * args.repeat
        if self.selected:
            self.total, self.done = len(self.selected) * args.repeat, 0

    def checkpoint(self):
        # Private SQLite data only. No prompts, generated source, replies or API keys.
        options = {k: str(v) if isinstance(v, Path) else v for k, v in vars(self.args).items()
                   if k not in ("json", "out", "command", "retry_rows", "swe_predictions")}
        options.update(preview=False, control_file=None, retain_cases=False)
        options.pop("_advisor", None)
        if self.args.dataset:
            options["dataset"] = str(Path(self.args.dataset).expanduser().absolute())
        return dict(version=__version__, dataset=self.dataset_digest, args=options,
                    jobs=[j.private() for j in self.jobs])

    def interrupt(self, kind, reason):
        if not self.cancelled.is_set():
            self.cancelled.set()
            for active in (self.client, *self.judges, *self.extras):
                if active:
                    threading.Thread(target=active.cancel, daemon=True).start()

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
            options.update(kv_type=job.kv_type, draft=job.draft, concurrency=max(job.concurrency, job.batch or 1))
        if job.anonymous and job.backend in SERVICES:
            options["anonymous"] = True
        self.client = client_class(job.backend, job.model, **options)
        self.client.sampling = self.sampling
        try:
            self.client.__enter__()
        except BaseException:
            self.client = None  # Both adapters clean up their own failed entry.
            raise
        for row in self.report["rows"]:
            if row["model"] == job.display:
                old = row["identity"]
                if any(old.get(k) and old[k] != self.client.identity.get(k)
                       for k in ("digest", "draft_digest", "manifest_digest", "binary_digest", "template", "tokenizer")):
                    self._close()
                    raise RuntimeError("恢复时检测到模型身份变化，请重新创建测试")

    def _preview(self, row, repeat):
        # Never attach these transient events to the report or checkpoint.
        available = 4096
        lock = threading.Lock()

        def emit(text):
            nonlocal available
            with lock:
                if not available:
                    return
                text = "".join(c for c in text[:available] if c.isprintable() or c in "\n\t")
                if text:
                    available -= len(text)
                    self._event(model=row["model"], suite=row["suite"], round=repeat,
                                phase="preview", preview=text)

        return emit if self.args.preview else None

    def _startup(self, row, job, settings, repeat):
        self._close()
        before = telemetry.host_memory() if job.backend != "demo" else None
        disk = telemetry.disk_io() if job.backend != "demo" else None
        started = time.monotonic()
        self._open(job)
        load = time.monotonic() - started
        loaded = telemetry.disk_io() if disk is not None else None
        try:
            # Use the live tokenizer before either completion, without warming
            # generation. Exclude prompt fitting from both measured latencies.
            prompt, expected = _prompt(job.input_tokens, f"{self.args.seed}/{repeat}",
                                       self.client.count if self.client else None)
            if self.client:
                self.client.on_text = self._preview(row, repeat)
                row["identity"] = dict(self.client.identity, model=label(job.backend, job.model))

                def call():
                    response = self.client.chat([dict(role="user", content=prompt)],
                                                max_tokens=self.args.output_tokens, seed=self.args.seed)
                    return _checked(response, expected)
                cold, warm = call(), call()
                if cold.get("prompt_tokens") != warm.get("prompt_tokens"):
                    raise RuntimeError("两次启动请求输入计数不一致")
            else:
                cold = _demo(job.model, settings, repeat)
                warm = _demo(job.model, settings, repeat)
                load = 1.6
            extra = dict(load_s=load, cold_s=load + cold["total_s"], warm_s=warm["total_s"])
            if disk and loaded:
                for field in ("read_bytes", "write_bytes"):
                    delta = loaded[field] - disk[field]
                    if delta >= 0:
                        extra["load_disk_" + field] = delta
                if extra.get("load_disk_read_bytes") and load > 0:
                    extra["load_disk_read_mbps"] = extra["load_disk_read_bytes"] / load / 1e6
            if cold.get("ttft_s") is not None:
                extra["cold_ttft_s"] = load + cold["ttft_s"]
            if warm.get("ttft_s") is not None:
                extra["warm_ttft_s"] = warm["ttft_s"]
            active = telemetry.host_memory() if before is not None else None
        finally:
            self._close()
        if active is not None:
            after = telemetry.host_memory()
            if after is not None:
                extra.update(reclaimed_bytes=active - after, post_unload_delta_bytes=after - before)
        row["samples"].append(dict(repeat=repeat, status="ok", digest=_digest([prompt]),
                                   input_tokens=expected, calls=[dict(_sample(cold), **extra), _sample(warm)]))

    def _soak(self, row, job, settings, repeat):
        duration = self.args.duration
        started = time.monotonic()
        elapsed = count = tokens = 0
        next_update = 0
        samples = []
        limit = max(64, 8192 // self.args.repeat)
        rng = random.Random(f"{self.args.seed}/{repeat}")
        try:
            while elapsed < duration and not self.cancelled.is_set():
                if self.control.path:
                    pause = time.monotonic()
                    if self._skip(row, repeat):
                        break
                    started += time.monotonic() - pause
                requests, _ = _wave(self.client, job.model, settings, f"{repeat}/{count}", 1, self.cancelled)
                count += 1
                sample = requests[0]
                sample["repeat"] = repeat
                if sample["status"] != "ok":
                    samples.append(sample)
                    tokens = None
                    break
                call = sample["calls"][0]
                tokens = tokens + call["completion_tokens"] if tokens is not None and "completion_tokens" in call else None
                elapsed = (time.monotonic() - started if self.client else
                           elapsed + max(.01, call["total_s"], duration / 240))
                sample["elapsed_s"] = elapsed
                # Reservoir sampling gives every completed request the same
                # chance of inclusion. Keep exact request and token totals.
                if count <= limit:
                    samples.append(sample)
                elif (index := rng.randrange(count)) < limit:
                    samples[index] = sample
                if elapsed >= next_update or elapsed >= duration:
                    self._event(model=job.display, suite="soak", round=repeat, phase="soak", requests=count,
                                elapsed_s=elapsed, duration_s=duration)
                    next_update = elapsed + max(1, duration / 4096)
        finally:
            samples.sort(key=lambda s: s.get("elapsed_s", float("inf")))
            row["samples"].extend(samples)
            row.setdefault("timeline", []).extend(
                dict(repeat=repeat, elapsed_s=s["elapsed_s"], generation_tps=s["calls"][0].get("generation_tps"),
                     total_s=s["calls"][0].get("total_s")) for s in samples if "elapsed_s" in s)
            window = soak_window(samples, elapsed, repeat)
            window.update(requests=count, retained=len(samples), sampled=count > len(samples),
                          completion_tokens=tokens)
            row.setdefault("windows", []).append(window)

    def _resident(self, row, job, settings, repeat):
        # Service owners control physical memory. Never start or unload a
        # managed process here. Only the shared service can attest residency.
        clients = []
        stopped = threading.Event()
        with ExitStack() as stack:
            stack.callback(self.extras.clear)
            if job.backend != "demo":
                base = capacity.sample()
                policy = capacity.default_policy(base.get("physical"))
                if ((base.get("available") or 0) < policy["warning"]
                        or base.get("pressure") in ("warning", "critical")):
                    raise RuntimeError("本机内存余量不足，已停止多模型请求")

                def pressure(level, reason):
                    stopped.set()
                    for peer in tuple(self.extras):
                        peer.cancel()

                guard = capacity.Monitor(policy, base, pressure, lambda _: None)
                guard.start()
                stack.callback(guard.stop)
            for backend, model, url, anonymous in job.residents:
                peer = None
                if backend != "demo":
                    peer = stack.enter_context(endpoints.Client(
                        backend, model, url=url, context=job.context, timeout=self.args.timeout, anonymous=anonymous))
                    self.extras.append(peer)
                    peer.sampling = self.sampling
                    peer.on_text = self._preview(row, repeat)
                clients.append((peer, model))

            def loaded(peer, model):
                if peer is None:
                    return True
                names = peer.loaded_models()
                return None if names is None else model in names or model + ":latest" in names

            if stopped.is_set() or self.cancelled.is_set():
                raise InterruptedError("多模型请求已停止")
            before = [loaded(peer, name) for peer, name in clients]
            if False in before:
                raise RuntimeError("请先在本机服务中载入全部指定模型")
            samples, wave = _wave(self.client, job.model, settings, repeat, len(clients), self.cancelled,
                                  residents=clients)
            after = [loaded(peer, name) for peer, name in clients]
            wave.update(resident_before=before, resident_after=after)
            for i, sample in enumerate(samples):
                if sample["status"] == "ok" and not (before[i] and after[i]):
                    sample.update(status="unverified", reason="已并行请求，服务未证实模型同时驻留")
            row["samples"].extend(samples)
            row["waves"].append(wave)

    def _record(self, job, case, item, answer):
        index = self.row_numbers[job.display, case["suite"]]
        self.reviews.record(index, job, case, item, answer)
        self.report["retained_cases"] = self.report.get("retained_cases", 0) + 1

    def _skip(self, row, repeat, case=None):
        fields = dict(model=row["model"], suite=row["suite"], round=repeat)
        if case:
            fields["case_id"] = case["id"]
        pauses = self.control.pauses
        skip = self.control.boundary(self.cancelled, self._event, **fields)
        if self.control.pauses != pauses:
            row["paused"] = True
        if skip:
            row["samples"].append(dict(repeat=repeat, id=fields.get("case_id"), status="unverified",
                                       digest=case["digest"] if case else _digest([repeat]),
                                       reason="user_skipped", calls=[]))
        return skip or self.cancelled.is_set()

    def _iteration(self, row, job, settings, repeat, pending):
        args, suite = self.args, row["suite"]
        if self.client:
            self.client.on_text = self._preview(row, repeat)
        if suite not in tasks.SUITES and self._skip(row, repeat):
            return
        if suite == "conversation":
            row["samples"].append(_conversation(self.client, job, settings, repeat))
        elif suite == "prefix":
            row["samples"].append(_prefix(self.client, job, settings, repeat))
        elif suite == "startup":
            self._startup(row, job, settings, repeat)
        elif suite == "soak":
            self._soak(row, job, settings, repeat)
        elif suite == "resident":
            self._resident(row, job, settings, repeat)
        elif suite in ("performance", "stress", "mixed", "prefill", "decode"):
            samples, wave = _wave(self.client, job.model, settings, repeat, settings["width"], self.cancelled)
            row["samples"].extend(samples)
            row["waves"].append(wave)
        elif suite in ("embedding", "reranker"):
            from . import experiments
            grade = experiments.evaluate(suite, self.client, seed=args.seed, batch_size=job.batch)
            row["samples"].append(dict(repeat=repeat, status=grade["status"], reason=grade["reason"],
                                       digest=experiments.digest(suite, seed=args.seed), details=grade["details"],
                                       calls=[_sample(c) for c in grade["calls"]]))
        else:
            count = self.client.count if self.client and suite == "long" else None
            options = dict(seed=args.seed, context=job.context, limit=args.limit, **self.filters)
            total = len(self.custom) if suite == "custom" else tasks.count_cases(suite, **options)
            if not total:
                raise ValueError("指定语言和难度下没有可用题目")
            cases = self.custom if suite == "custom" else tasks.iter_cases(suite, count=count, **options)
            for i, case in enumerate(cases, 1):
                if self.cancelled.is_set():
                    break
                self._event(model=job.display, suite=suite, round=repeat, phase="case", cases=i-1,
                            case_id=case["id"], case_index=i, case_total=total)
                if self._skip(row, repeat, case):
                    continue
                sample = _grade(case, self.client, settings, repeat, pending, self.judges, self.export,
                                (lambda c, s, a: self._record(job, c, s, a)) if self.reviews else None)
                row["samples"].append(sample)
                if sample["status"] == "error" and isinstance(self.client, lab_local.Client):
                    raise RuntimeError(sample["reason"])

    def _measure(self, row, job):
        if self.args.judge_model and job.backend != "demo" and row["suite"] in tasks.SUITES:
            configs = [(self.args.judge_model, self.args.judge_url),
                       *zip(self.args.judge_peer, self.args.judge_peer_url, strict=True)]
            self.judges = [endpoints.Client("openai", m, url=u, timeout=self.args.timeout) for m,u in configs]
        try:
            if self.predictions:
                with self.predictions.write(row, self.cancelled) as export:
                    self.export = export
                    self._measure_row(row, job)
            else:
                self._measure_row(row, job)
        finally:
            self.export = None
            for judge in self.judges:
                judge.close()
            self.judges.clear()
            if self.client:
                self.client.on_text = None

    def _measure_row(self, row, job):
        args, suite = self.args, row["suite"]
        width = job.concurrency if suite in ("mixed", "stress") else (
            (job.batch or 1) if suite in ("performance", "decode", "prefill") else 1)
        target = min(args.input_tokens if args.input_sizes else job.input_tokens, 128) if suite == "decode" else job.input_tokens
        if suite == "conversation":
            target = min(256, target)
        settings = dict(self.settings, context=job.context, input_tokens=target, concurrency=job.concurrency,
                        suite=suite, width=width, output_tokens=1 if suite == "prefill" else job.output_tokens or args.output_tokens)
        row["variant"].update(input_tokens=target, output_tokens=settings["output_tokens"])
        if suite == "resident":
            row["variant"].update(residents=[dict(backend=b, model=m) for b, m, _, _ in job.residents])
            row["waves"] = []
        if job.backend != "demo" and args.power_source != "auto" and telemetry.power_source() != args.power_source:
            raise RuntimeError("指定电源状态与实测不符或无法核实")
        if suite != "startup":
            self._open(job)
        if self.client:
            row["identity"] = dict(self.client.identity, model=label(job.backend, job.model))
        if suite in ("prefix", "conversation"):
            pair = _prefix if suite == "prefix" else _conversation
            for i in range(args.warmup):
                if self.cancelled.is_set():
                    return
                pair(self.client, job, settings, -i-1)
        if suite in ("performance", "stress", "soak", "mixed", "prefill", "decode"):
            row["waves"] = []
            for i in range(args.warmup):
                if self.cancelled.is_set():
                    return
                samples, _ = _wave(self.client, job.model, settings, -i-1, width, self.cancelled)
                if any(s["status"] == "error" for s in samples):
                    raise RuntimeError("预热失败 · " + next(s["reason"] for s in samples if s["status"] == "error"))
        pending = [] if args.judge_image else None
        monitor = None
        if job.backend != "demo":
            interval = max(1, args.duration * args.repeat / 4096) if suite == "soak" else 1
            monitor = telemetry.Monitor(emit=lambda s: self._event(
                "lab_telemetry", model=job.display, suite=suite, sample=s), interval=min(interval, 3600),
                bandwidth_peak_gbps=args.peak_gbps)
            monitor.start()
            settings["monitor"] = monitor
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
                if suite == "soak" and tokens is not None:
                    totals = [s["completion_tokens"] for s in row.get("windows", [])]
                    tokens = sum(totals) if totals and None not in totals else None
                if self.judges or row.get("paused"):
                    tokens = None
                row["telemetry"] = monitor.summary(completion_tokens=tokens)
                if args.power_source != "auto" and row["telemetry"].get("power_source") != args.power_source:
                    row.update(status="partial", reason="无法持续核实指定电源状态")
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
                item.update(status=grade["status"], reason=grade["reason"])
                item["details"].update(grade["details"])
                if self.reviews:
                    self._record(job, case, item, text)
        row["workload"] = _digest(s["digest"] for s in row["samples"])

    def _run_job(self, job):
        try:
            for suite in job.suites:
                if self.cancelled.is_set():
                    return
                if self.selected and (job.display, suite) not in self.selected:
                    continue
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
                summarize(row, self.settings)
                compare(self.report["rows"], row)
                self.report["rows"].append(row)
                self.save(self.report)
                self._event(model=job.display, suite=suite, status=row["status"], reason=row.get("reason"))
        finally:
            self._close()

    def run(self):
        if self.args.retain_cases:
            self.reviews = lab_controls.Reviews(self.home, self.report["run"])
        try:
            return self._run()
        finally:
            if self.reviews:
                self.reviews.close()

    def _run(self):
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
            if len(ordered) < sum(len(j.suites) for j in self.jobs):
                states.add("partial")
            report["status"] = ("stopped" if self.cancelled.is_set() else
                                "complete" if states == {"complete"} else
                                "failed" if states == {"failed"} else "partial")
        except ReleaseFailure as exc:
            report.update(status="failed", reason=_reason(exc), release_unconfirmed=True)
        except ERRORS as exc:
            report.update(status="failed", reason=_reason(exc))
        if self.power_baseline:
            lab_evidence.pair_power(report, self.power_baseline)
        quality_controls(report)
        report["curves"] = curves(report)
        self.save(report)
        self._event("session_end", status=report["status"], reason=report.get("reason"))
        return report
