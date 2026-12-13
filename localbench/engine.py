"""Single writer and single active request, with independently cancellable workers."""
from __future__ import annotations

import contextlib
import queue
import threading
import time
import uuid

from . import adapters, capacity, judge, planning, simulation, suites
from .simulation import NANO


class Halt(Exception):
    def __init__(self, reason, status="paused"):
        super().__init__(reason)
        self.status = status


def recover(store):
    """Only call with the exclusive execution lock. Never adopt an unknown PID."""
    for resource in store.outstanding():
        kind = resource["kind"]
        release = judge.recover if kind == "docker" else adapters.recover
        if kind not in ("docker", "mlx", "ollama") or not release(resource):
            raise Halt("无法核实上次运行的资源归属或释放结果，队列已锁定", "locked")
        store.release(resource["id"])


def remaining(plan, data):
    """Committed keys are immutable. An interrupted timing window starts afresh."""
    rows = data["attempts"]
    events = data["events"]
    for g in planning.groups(plan):
        same = [r for r in rows if (r["config"], r["phase"], r["context"]) == g[:3]]
        if g.phase == "soak":
            started = [e for e in events if e["event"] == "soak_start" and e["config"] == g.config]
            if any(e["event"] == "soak_end" and e["config"] == g.config
                   and e.get("status") == "complete" for e in events):
                continue
            yield g._replace(round=g.round + 100 * len(started))
            continue
        if g.phase == "short" and same:
            epoch = max(r["round"] // 100 for r in same)
            active = [r for r in same if r["round"] // 100 == epoch]
            required = 30 if plan["review"] else 5
            if len(active) < required or any(r["status"] in ("interrupted", "incomplete") for r in active):
                yield g._replace(round=g.round + 100 * (epoch + 1))
            continue
        seen = {r["case"] for r in same if r["round"] == g.round}
        left = tuple(case for case in g.cases if case not in seen)
        if left:
            yield g._replace(cases=left)


class Runner:
    def __init__(self, store, run, emit, *, calibrate=False, window=None, clock=None):
        self.store, self.run, self.emit = store, run, emit
        self.data = store.data(run)
        self.plan = self.data["plan"]
        self.window, self.calibrate = window, calibrate
        self.sim = self.plan["synthetic"]
        self.clock = clock or (simulation.Clock(time.time()) if self.sim else time)
        self.session = uuid.uuid4().hex
        self.origin = self.clock.monotonic_ns()
        self.label = self.group = self.case = None
        self.backend = self.monitor = self.loaded = None
        self.pending = []
        self.resources = []
        self.samples = queue.SimpleQueue()
        self.stop = self.alarm = self.warning = None
        self.last_pressure = self.plan["baseline"].get("pressure")
        self.observed_peaks = {}
        self.base_available = None
        self.stage = None
        self.input_tokens = None
        self.verified = {}
        self.available = self.plan["baseline"]["available"]
        self.completed = 0
        self.eta = None
        self.next_sample = 0
        self.jobs = []

    def ns(self):
        return self.clock.monotonic_ns() - self.origin

    def record(self, event, **extra):
        row = dict(event=event, session=self.session, ns=self.ns(), config=self.label,
                   case=self.case, phase=self.group.phase if self.group else None,
                   completed=self.completed, total=self.plan["workload"]["requests"],
                   remaining_seconds=self.eta, available=self.available, pressure=self.last_pressure,
                   input_tokens=self.input_tokens)
        if self.window and self.clock.time() >= self.window.end:
            row["grace_seconds"] = max(0, self.window.end + 60 - self.clock.time())
        if self.group:
            row.update(round=self.group.round, context=self.group.context)
        row.update(extra)
        return row

    def note(self, name, **extra):
        self.emit(self.store.event(self.run, self.record(name, **extra)))

    def interrupt(self, status, reason):
        self.stop = Halt(reason, status)
        if self.backend:
            self.backend.cancel()

    def pressure(self, level, reason):
        self.alarm = (level, reason, self.ns())
        if level != "warning":
            self.interrupt("stopped", reason)

    def sample(self, row):
        self.samples.put(dict(row, session=self.session, config=self.label, ns=self.ns(),
                              phase=self.group.phase, stage=self.stage, context=self.group.context))

    def flush(self):
        while not self.samples.empty():
            row = self.samples.get()
            self.store.sample(self.run, row)
            if row.get("available") is not None:
                self.available = row["available"]
                if row["phase"] == "retrieval" and self.base_available is not None:
                    peaks = self.observed_peaks.setdefault(row["config"], {})
                    ctx = row["context"]
                    peaks[ctx] = max(peaks.get(ctx, 0), self.base_available - self.available)
            if row.get("pressure"):
                self.last_pressure = row["pressure"]
        if self.alarm:
            level, reason, ns = self.alarm
            self.alarm = None
            self.note("resource_" + level, ns=ns, reason=reason)
            if level == "warning":
                self.warning = Halt(reason)

    def check(self, *, dispatch=False):
        self.flush()
        if self.stop:
            raise self.stop
        if dispatch and self.warning:
            raise self.warning
        if dispatch and self.window and not self.window.fits(self.clock.time(), 0):
            raise Halt("已到窗口截止时间")

    def register(self, resource):
        self.resources.append(self.store.resource(self.run, resource))

    def released(self):
        for key in self.resources:
            self.store.release(key)
        self.resources.clear()

    def release(self):
        if self.loaded is None:
            return
        try:
            ok = self.backend.close() if self.backend else self.plan["fault"] != "leak"
        except Exception:
            ok = False
        finally:
            if self.monitor:
                self.monitor.stop()
                self.monitor = None
            self.flush()
            self.backend = self.loaded = None
        if not ok:
            self.note("release_failed")
            raise Halt("无法核实受管资源已释放，队列已锁定", "locked")
        self.released()
        post = simulation.machine() if self.sim else capacity.sample()
        self.note("released", pressure=post.get("pressure"), available=post.get("available"))

    def prepare(self, g):
        if self.loaded and (self.loaded != (g.config, g.context) or g.phase == "first"):
            self.release()
        self.group, self.label, self.case = g, g.config, None
        self.check(dispatch=True)
        config = self.plan["configs"][g.config]
        if config.get("max_context") and config["max_context"] < g.context:
            if g.phase in ("retrieval", "soak", "document"):
                self.note("not_applicable", reason="超过模型上下文上限")
                self.completed += len(g.cases)
                return False
            raise Halt("模型不支持基础 8192 窗口", "blocked")
        if self.window and not self.window.fits(self.clock.time(), planning.cost(self.plan, g, fallback=True)):
            raise Halt("剩余窗口不足以完成下一组，已保存进度。可另选较短预设")
        if self.loaded:
            return True
        base = simulation.machine() if self.sim else capacity.baseline()
        self.available = self.base_available = base["available"]
        self.last_pressure = base.get("pressure")
        policy = dict(self.plan["policy"], calibrated_context=self.verified.get(g.config, 0),
                      observed_peaks=self.observed_peaks.get(g.config, {}))
        verdict = planning.preflight(self.plan, g.config, g.context, base, policy)
        self.store.sample(self.run, dict(base, phase="baseline", config=g.config,
                                        session=self.session, ns=self.ns()))
        self.note("preflight", **verdict)
        level = verdict["level"]
        reason = "、".join(verdict["reasons"])
        if level == "blocked":
            raise Halt(reason, "blocked")
        if level != "ok" and (self.window or not self.calibrate or
                              (level == "high" and not verdict["calibration_allowed"])):
            raise Halt(reason + "。需安全余量与前台校准，未加载")
        self.check(dispatch=True)
        self.loaded = (g.config, g.context)
        if not self.sim:
            self.backend = adapters.open_backend(config, self.register)
            self.monitor = capacity.Monitor(policy, base, self.pressure, self.sample).start()
        self.started = False
        self.next_sample = self.ns()
        return True

    def advance(self, seconds):
        """Replay the same call sites and observation queue with no real delay."""
        end = self.ns() + round(seconds * NANO)
        while self.next_sample <= end:
            self.clock.sleep((self.next_sample - self.ns()) / NANO)
            row = dict(simulation.machine(), period_s=20)
            c = self.plan["configs"][self.label]
            row["available"] -= c["weights"] + self.group.context * 131072
            if self.plan["fault"] == "critical":
                row.update(available=6 << 30, pressure="critical")
                self.pressure("emergency", "模拟内存压力 critical")
            self.sample(row)
            self.next_sample += 20 * NANO
            self.check()
        self.clock.sleep((end - self.ns()) / NANO)

    @contextlib.contextmanager
    def watchdog(self, seconds):
        """Cover stalled imports, tokenizer IPC and reads, including a sleeping host."""
        done, expired = threading.Event(), threading.Event()
        start = self.ns()

        def watch():
            while not done.wait(.1):
                if (self.ns() - start >= seconds * NANO or
                        (self.window and self.clock.time() >= self.window.end + 60)):
                    expired.set()
                    if self.backend:
                        self.backend.cancel()
                    return

        if not self.sim:
            worker = threading.Thread(target=watch, daemon=True)
            worker.start()
        try:
            yield
        finally:
            done.set()
            if not self.sim:
                worker.join()
            self.check()
            if self.window and self.clock.time() >= self.window.end + 60:
                raise Halt("夜间宽限已结束")
            if expired.is_set() or self.ns() - start > seconds * NANO:
                raise TimeoutError

    def generate(self, row, prompt, options):
        if self.sim:
            stream = simulation.response(self.plan["configs"][self.label]["name"],
                                         row, prompt, self.plan["fault"], self.advance)
        else:
            stream = self.backend.generate(prompt["prompt"], options)
        parts, token_times = [], []
        thinking = False
        counters = None
        for chunk in stream:
            now = self.ns()
            self.check()
            kind = chunk["type"]
            if kind == "done":
                counters = {k: v for k, v in chunk.items() if k not in ("type", "text", "thinking", "message")}
                row.setdefault("end_ns", now)
                break
            if kind == "stream_end":
                row.setdefault("end_ns", now)
                continue
            if kind == "progress":
                self.note("prefill", input_tokens=chunk["processed"], processed=chunk["processed"], input_total=chunk["total"])
                continue
            if chunk.get("token_aligned"):
                self.stage = "decode"
                token_times.append(now)
            if kind == "thinking" and not thinking:
                self.note("thinking", ns=now)
                thinking = True
            if kind == "text":
                text = chunk.get("text", "")
                parts.append(text)
                if text.strip() and row["first_ns"] is None:
                    row["first_ns"] = now
                    self.note("first_text", ns=now, ms=(now - row["start_ns"]) / 1e6)
        if counters is None:
            raise EOFError
        if token_times and len(token_times) == counters.get("eval_count"):
            counters.update(first_token_ns=token_times[0], last_token_ns=token_times[-1])
        else:
            counters["token_aligned"] = False
        if counters.get("text_separable") is False:
            row["first_ns"] = None
        if row.get("startup") is not None:
            counters["resident_before"] = row["startup"].get("resident_before")
        row.update(counters=counters, normal=True)
        return "".join(parts)

    def grade(self, row, q, answer):
        phase, counters = row["phase"], row["counters"]
        if self.plan["retain_raw"]:
            row["raw"] = answer
        if phase in ("soak", "retrieval", "document"):
            row["length"] = suites.verify_length(q, counters, row["context"])
        if counters.get("done_reason") in ("length", "limit", "max_tokens"):
            reason = "thinking_limit" if not answer.strip() and counters.get("thinking_tokens") else "output_limit"
            row.update(status="fail", reason=reason)
        elif phase == "python":
            if self.sim:
                row.update(status=answer, reason="synthetic")
            else:
                row.update(status="pending", reason="awaiting_judge")
                self.pending.append((row, answer))
        else:
            row.update(suites.grade(q, answer))

    def request(self, g, case, cutoff=None, extra=False):
        self.check(dispatch=True)
        self.group, self.case = g, case
        self.input_tokens = None
        seed = self.plan["seed"]
        if g.phase in ("zh", "python"):
            seed = (seed + g.round - 1) % 2**31
        limit = planning.timeout(self.plan, g)
        if self.window:
            limit = self.window.timeout(self.clock.time(), limit)
        options = dict(self.plan["options"], context=g.context, seed=seed, timeout=limit,
                       max_tokens=1024 if g.phase == "python" else 256)
        row = dict(session=self.session, config=self.label, phase=g.phase, case=case,
                   context=g.context, round=g.round, normal=False, first_ns=None,
                   counters={}, options=options, start_ns=self.ns(), fields=[])
        self.emit(self.store.dispatch(self.run, row, self.record("dispatch")))
        failure = None
        try:
            with self.watchdog(limit):
                row["start_ns"] = self.ns()
                if not self.started:
                    self.stage = "load" if self.plan["configs"][g.config]["backend"] == "mlx" else None
                    self.check(dispatch=True)
                    setup = {"resident_before": False} if self.sim else self.backend.start()
                    self.started = True
                    self.note("ready", diagnostics=setup)
                    row["startup"] = setup
                count = len if self.sim else self.backend.count
                try:
                    q = suites.question(case, seed, g.context, count)
                except NotImplementedError:
                    q = suites.question(case, seed, g.context)
                self.input_tokens = q["input_tokens"]
                row.update(prompt_digest=q["digest"], input_tokens=self.input_tokens)
                self.check(dispatch=True)
                row["started_ns"] = self.ns()
                if g.phase != "first":
                    row["start_ns"] = row["started_ns"]
                self.stage = "prefill" if self.plan["configs"][g.config]["backend"] == "mlx" else None
                answer = self.generate(row, q, options)
                self.stage = None
            self.grade(row, q, answer)
        except Halt as exc:
            row.update(status="incomplete", reason=str(exc), normal=False)
            failure = exc
        except TimeoutError:
            row.update(status="fail", reason="timeout", normal=False)
            # A timed out worker may have unread tokens. Never reuse that stream.
            if not self.sim:
                self.release()
        except Exception as exc:
            reason = "disconnect" if isinstance(exc, (EOFError, ConnectionError)) else "backend_error"
            if isinstance(exc, adapters.DriftError):
                reason = "configuration_changed"
            row.update(status="incomplete", reason=reason, normal=False)
            failure = Halt(reason + " · " + type(exc).__name__)
        row.setdefault("end_ns", self.ns())
        if cutoff is not None:
            row["in_window"] = row["end_ns"] <= cutoff
        elif not extra:
            self.completed += 1
        self.finish(row)
        if failure:
            raise failure
        return row

    def finish(self, row):
        event = self.record("result", config=row["config"], case=row["case"],
                            phase=row["phase"], round=row["round"], context=row["context"],
                            status=row["status"], reason=row.get("reason", ""))
        self.emit(self.store.finish(self.run, row, event))

    def soak(self, g):
        rows = [r for r in self.store.data(self.run)["attempts"]
                if (r["config"], r["phase"], r["context"]) == (g.config, "retrieval", g.context)]
        if len(rows) != 9 or not all(r.get("length") == "verified" and r["status"] == "pass" for r in rows):
            self.note("soak_skipped", reason="目标档未完整通过 9 道检索题")
            return
        duration = self.plan["soak_seconds"]
        if self.plan["fault"] == "short-soak":
            duration = min(duration, 240)
        start = self.ns()
        cutoff = start + duration * NANO
        self.note("soak_start", ns=start, planned_s=duration)
        index = 0
        status = "interrupted"
        try:
            while self.ns() < cutoff:
                index += 1
                row = self.request(g, f"soak-{index:06}", cutoff)
                if not row["normal"]:
                    raise Halt("持续测试请求未正常结束")
                self.estimate()
                if self.eta is not None:
                    self.eta = max(0, self.eta - (self.ns() - start) / NANO)
            status = "complete"
        finally:
            elapsed = (self.ns() - start) / NANO
            self.note("soak_end", elapsed_s=elapsed, tail_s=max(0, elapsed - duration), status=status)

    def grade_pending(self):
        if not self.pending:
            return
        try:
            judge.check(self.plan["image"])
            ready = True
        except (RuntimeError, ValueError, OSError):
            ready = False
        while self.pending:
            self.check(dispatch=True)
            row, code = self.pending.pop(0)
            if ready:
                verdict = judge.grade(row["case"], code, self.plan["image"], self.register)
            else:
                verdict = dict(status="incomplete", reason="judge_unavailable")
            del code
            row.update(verdict)
            self.finish(row)
            if not verdict.get("released", True):
                self.note("release_failed")
                raise Halt("未核实判题容器已回收，队列已锁定", "locked")
            self.released()

    def restore_calibration(self, rows):
        # Safety evidence may span sessions only after a fresh identity check.
        # Timing samples from interrupted short/soak rounds are never spliced.
        tiers = {}
        for r in rows:
            if r["phase"] == "retrieval" and r.get("length") == "verified" and r.get("normal"):
                tiers.setdefault((r["config"], r["context"]), set()).add(r["case"])
        for (label, ctx), cases in tiers.items():
            if len(cases) == 9:
                self.verified[label] = max(self.verified.get(label, 0), ctx)

    def estimate(self):
        remaining = [planning.cost(self.plan, job) for job in self.jobs]
        self.eta = round(sum(remaining), 2) if None not in remaining else None

    def execute(self):
        self.store.status(self.run, "running")
        self.note("session_start", synthetic=self.sim, plan_id=self.plan["id"])
        status, reason = "complete", ""
        try:
            recover(self.store)
            self.store.interrupt(self.run)
            self.data = self.store.data(self.run)
            if self.window and self.clock.time() >= self.window.end:
                raise Halt("已错过计划窗口，不补跑", "expired")
            if self.plan != planning.seal(self.plan):
                raise Halt("计划校验失败", "blocked")
            changed = planning.changes(self.plan)
            if changed:
                self.note("configuration_changed", fields=changed)
                raise Halt("配置变化，等待复核 · " + ", ".join(changed))
            self.restore_calibration(self.data["attempts"])
            self.jobs = list(remaining(self.plan, self.data))
            self.completed = self.plan["workload"]["requests"] - sum(len(g.cases) for g in self.jobs)
            try:
                while self.jobs:
                    self.estimate()
                    g = self.jobs[0]
                    if self.prepare(g):
                        if g.phase == "soak":
                            self.soak(g)
                        else:
                            rows = []
                            for i, case in enumerate(g.cases):
                                if self.loaded is None:
                                    self.prepare(g._replace(cases=g.cases[i:]))
                                if g.phase == "short" and not self.started:
                                    # New worker, e.g. after timeout. Warm it without changing the score.
                                    warm = g._replace(phase="recovery_warmup", cases=("warmup",),
                                                      round=10 * g.round + i)
                                    warmed = self.request(warm, "warmup", extra=True)
                                    if not warmed["normal"]:
                                        raise Halt("恢复预热失败")
                                rows.append(self.request(g, case))
                                self.jobs[0] = g._replace(cases=g.cases[i+1:])
                                self.estimate()
                            if g.phase == "retrieval":
                                self.restore_calibration(self.data["attempts"] + rows)
                    self.jobs.pop(0)
            finally:
                self.release()
            if self.warning:
                raise self.warning
            self.check()
            self.grade_pending()
            self.check()
            if any(r["status"] in ("incomplete", "interrupted")
                   and r["phase"] not in ("short", "soak")
                   for r in self.store.data(self.run)["attempts"]):
                status, reason = "incomplete", "有未判定的题目，保留首次派发记录"
        except Halt as exc:
            status, reason = exc.status, str(exc)
        except Exception as exc:
            status, reason = "paused", f"运行环境异常 · {type(exc).__name__}"
        finally:
            self.pending.clear()
            self.store.interrupt(self.run)
        self.store.status(self.run, status, reason)
        self.eta = 0 if status == "complete" else None
        self.note("session_end", status=status, reason=reason)
        return status
