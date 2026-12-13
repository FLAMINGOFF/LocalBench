"""Byte-based planning, live protection and offline memory accounting.

The wired limit, recommended Metal working set and host budget are independent.
Unknown terms stay unknown. Lower bounds may reject a load but never clear one.
"""

from __future__ import annotations

import ctypes as ct
import os
import platform
import shutil
import statistics
import sys
import threading
import time
from collections import defaultdict
from functools import lru_cache

import psutil

GIB = 1 << 30
PERIOD = 0.2
GAP = 5.0
_FIELDS = ("physical", "available", "wired", "compressed", "cached", "swap")
_PRESSURE = {1: "normal", 2: "warning", 4: "critical"}


@lru_cache(maxsize=1)
def _darwin():
    return ct.CDLL("/usr/lib/libSystem.B.dylib")


def _sysctl(name, *, string=False):
    if sys.platform != "darwin":
        return None
    buf = ct.create_string_buffer(256)
    size = ct.c_size_t(len(buf))
    try:
        error = _darwin().sysctlbyname(name.encode(), buf, ct.byref(size), None, 0)
    except (AttributeError, OSError):
        return None
    if error:
        return None
    if string:
        return buf.value.decode("utf-8", "replace")
    return int.from_bytes(buf.raw[:size.value], sys.byteorder)


def _mac_vm():
    """Read HOST_VM_INFO64 directly, avoiding five vm_stat processes per second."""
    lib = _darwin()
    host = lib.mach_host_self()
    try:
        stats = (ct.c_uint32 * 64)()
        size = ct.c_uint32(len(stats))
        if lib.host_statistics64(host, 4, stats, ct.byref(size)) or size.value < 35:
            return None, None
        # vm_statistics64_data_t.compressor_page_count and external_page_count.
        page = os.sysconf("SC_PAGE_SIZE")
        return stats[32] * page, stats[34] * page
    finally:
        task = ct.c_uint32.in_dll(lib, "mach_task_self_")
        lib.mach_port_deallocate(task, host)


def _metal_limit():
    """Query the device, never infer a hard cap from a fraction of RAM."""
    if sys.platform != "darwin":
        return None
    try:
        metal = ct.CDLL("/System/Library/Frameworks/Metal.framework/Metal")
        objc = ct.CDLL("/usr/lib/libobjc.A.dylib")
        objc.sel_registerName.restype = ct.c_void_p
        metal.MTLCreateSystemDefaultDevice.restype = ct.c_void_p
        gpu = metal.MTLCreateSystemDefaultDevice()
        if not gpu:
            return None
        try:
            send = objc.objc_msgSend
            send.argtypes = (ct.c_void_p, ct.c_void_p)
            send.restype = ct.c_uint64
            return send(gpu, objc.sel_registerName(b"recommendedMaxWorkingSetSize")) or None
        finally:
            objc.objc_release(ct.c_void_p(gpu))
    except (AttributeError, OSError):
        return None


def sample() -> dict:
    mem = psutil.virtual_memory()
    values = {
        "physical": mem.total,
        "available": mem.available,
        "wired": getattr(mem, "wired", None),
        "compressed": None,
        "cached": getattr(mem, "cached", None),
        "pressure": None,
        "swap": None,
    }
    try:
        values["swap"] = psutil.swap_memory().used
    except (OSError, RuntimeError):
        pass
    if sys.platform == "darwin":
        values["pressure"] = _PRESSURE.get(_sysctl("kern.memorystatus_vm_pressure_level"))
        try:
            values["compressed"], values["cached"] = _mac_vm()
        except (OSError, ValueError, AttributeError):
            pass
    return values


def device() -> dict:
    wired_mb = _sysctl("iogpu.wired_limit_mb")
    return {
        **sample(),
        "chip": _sysctl("machdep.cpu.brand_string", string=True) or platform.machine(),
        "os": platform.platform(),
        "disk_free": shutil.disk_usage(os.getcwd()).free,
        "metal": _metal_limit(),
        "wired_limit": wired_mb * (1 << 20) if wired_mb else None,
    }


def baseline(seconds: float = 5) -> dict:
    """Measure an idle interval, retaining the worst pressure signal."""
    if seconds < 0:
        raise ValueError("基线时长不能为负")
    info = device()
    rows = []
    start = time.monotonic()
    while True:
        rows.append(sample())
        remaining = seconds - (time.monotonic() - start)
        if remaining <= 0:
            break
        time.sleep(min(remaining, PERIOD))
    for key in _FIELDS:
        observed = [r[key] for r in rows if r.get(key) is not None]
        info[key] = int(statistics.median(observed)) if observed else None
    available = [r["available"] for r in rows if r.get("available") is not None]
    info["spread"] = max(available) - min(available) if available else None
    info["stable"] = (
        len(available) == len(rows)
        and len(rows) > 1
        and info["spread"] <= max(GIB, info["physical"] // 50)
    )
    pressures = {r.get("pressure") for r in rows}
    info["pressure"] = next((p for p in ("critical", "warning", None, "normal") if p in pressures), None)
    info["sample_count"] = len(rows)
    info["duration_s"] = round(time.monotonic() - start, 3)
    return info


def _amount(value):
    return value if type(value) is int and value >= 0 else None


def default_policy(physical: int | None) -> dict:
    """Return planning and monitoring thresholds for the host, in bytes.

    These are initial protective settings, not measured working-set limits.
    Small hosts keep at least 4 GiB of reserve and trip on less swap growth.
    Unknown hosts retain the original workstation policy.
    """
    settings = (32, 16, 8, 8)
    if _amount(physical):
        for upper, profile in (
            (16, (4, 3, 2, 1)),
            (24, (6, 4, 2, 2)),
            (32, (8, 6, 3, 2)),
            (48, (12, 8, 4, 3)),
            (64, (16, 10, 5, 4)),
            (96, (24, 14, 7, 6)),
        ):
            if physical <= upper * GIB:
                settings = profile
                break
    return dict(zip(("reserve", "warning", "emergency", "swap_growth"),
                    (value * GIB for value in settings)))


def kv_bytes(kv: dict, context: int) -> int | None:
    """Compute actual per-layout allocations, including optional grouped scales.

    A 'parts' list describes disjoint groups of layers, each with its own
    layout and optional window. Unrecognized layouts have no numeric fallback.
    """
    if not kv or context <= 0:
        return None
    if kv.get("parts"):
        sizes = [kv_bytes(part, context) for part in kv["parts"]]
        return None if None in sizes else sum(sizes)
    try:
        window = kv.get("window", context)
        layers = _amount(kv.get("layers"))
        batch = _amount(kv.get("batch", 1))
        if not layers or not batch or not _amount(window):
            return None
        if kv["layout"] in ("gqa", "mha"):
            width = 2 * _amount(kv["heads"]) * _amount(kv["head_dim"])
        elif kv["layout"] == "mla":
            width = _amount(kv["kv_lora_rank"]) + _amount(kv["qk_rope_head_dim"])
        else:
            return None
        if not width:
            return None
        if "group_size" in kv:
            group = _amount(kv["group_size"])
            bits = _amount(kv["bits"])
            if not bits or not group or width % group:
                return None
            row = (width * bits + 7) // 8 + width // group * _amount(kv["scale_bytes"])
        else:
            size = _amount(kv.get("bytes", kv.get("bytes_per_element")))
            if not size:
                return None
            row = width * size
        return layers * batch * min(context, window) * row
    except (KeyError, TypeError):
        return None


def _gib(n):
    return f"{n / GIB:.2f} GiB"


def preflight(config: dict, context: int, base: dict, policy: dict) -> dict:
    """Return a decision for a single tier, before loading any weights."""
    if type(context) is not int or context <= 0:
        raise ValueError("上下文必须为正整数")
    blocked = list(config.get("errors") or [])
    high, near, missing = [], [], []
    policy = default_policy(base.get("physical")) | policy
    reserve = policy["reserve"]
    warning = policy["warning"]
    if _amount(reserve) is None or _amount(warning) is None:
        raise ValueError("内存策略必须使用非负整数字节数")
    available = _amount(base.get("available"))
    budget = max(0, available - reserve) if available is not None else None
    if budget is None:
        missing.append("可用内存")
    limit = _amount(config.get("max_context"))
    applicable = limit is None or context <= limit
    if not applicable:
        blocked.append(f"不适用：上下文上限 {limit} 小于 {context}")

    weights = _amount(config.get("weights")) or None
    resident = _amount(config.get("resident")) or weights
    kv = config.get("kv") or {}
    cache = kv_bytes(kv, context)
    verified = kv.get("verified") is True and cache is not None
    if not weights:
        missing.append("权重分片大小")
    if not verified:
        missing.append("KV 缓存布局或精度")
    extras = {}
    for key, label in (
        ("read_buffer", "读入缓冲"),
        ("conversion", "转换副本"),
        ("overhead", "运行时开销"),
        ("workspace_prefill", "预填充工作区"),
        ("workspace_decode", "解码工作区"),
    ):
        extras[key] = _amount(config.get(key))
        if extras[key] is None:
            missing.append(label)
    terms = {
        "load": [weights, extras["read_buffer"], extras["conversion"]],
        "prefill": [resident, cache if verified else None, extras["workspace_prefill"], extras["overhead"]],
        "decode": [resident, cache if verified else None, extras["workspace_decode"], extras["overhead"]],
    }
    phases = {k: sum(v) if None not in v else None for k, v in terms.items()}
    peak = max(phases.values()) if None not in phases.values() else None
    lower = max(sum(t for t in values if t is not None) for values in terms.values())
    margin = budget - peak if budget is not None and peak is not None else None
    if budget is not None:
        if lower > budget:
            blocked.append(f"整机预算至少超出 {_gib(lower - budget)}")
        elif lower * 10 >= budget * 9:
            near.append("预计峰值达到整机预算的 90%，建议降低档位")

    metal = _amount(base.get("metal")) or None
    gpu = _amount(config.get("gpu"))
    if metal is None or gpu is None:
        missing.append("Metal 建议值或 GPU 工作集")
    elif gpu > metal:
        high.append(f"GPU 工作集超过 Metal 建议值 {_gib(gpu - metal)}")
    elif gpu * 10 >= metal * 9:
        near.append("GPU 工作集达到 Metal 建议值的 90%，建议降低档位")

    need = config.get("wired_required")
    wired = _amount(config.get("wired"))
    limits = {
        "system": _amount(base.get("wired_limit")),
        "mlx": _amount(config.get("mlx_wired_limit")),
    }
    bound = min((x for x in limits.values() if x is not None), default=None)
    if need is True:
        if bound is None or wired is None:
            missing.append("锁定需求或限制")
        elif wired > bound:
            blocked.append(f"必须锁定的内存超限 {_gib(wired - bound)}")
    elif need is not False:
        missing.append("锁定需求")
    if base.get("pressure") in ("warning", "critical"):
        high.append("系统内存压力异常")
    elif base.get("pressure") != "normal":
        missing.append("系统内存压力")
    if base.get("stable") is False:
        high.append("空闲基线不稳定")
    elif base.get("stable") is not True:
        missing.append("基线稳定性")
    if _amount(base.get("swap")) is None:
        missing.append("交换空间基线")
    if available is not None and available < warning:
        high.append("基线可用量低于预警线")
    projection = _growth(policy.get("observed_peaks") or {})["projected_peak"].get(str(context))
    if projection is not None and budget is not None and projection * 10 >= budget * 9:
        high.append(f"8K 与 32K 的峰值外推为 {_gib(projection)}，接近或超过整机预算")

    # For foreground calibration only, bound the next tier and require spare
    # room even after accounting for an unverified but estimated cache.
    prior = policy.get("calibrated_context") or 0
    ceiling = 8192 if prior < 8192 else 32768 if prior < 32768 else min(131072, prior * 2)
    provisional = lower
    if not verified and cache:
        provisional = max(lower, max(sum(x or 0 for x in terms[k]) for k in ("prefill", "decode")) + cache)
        if budget is not None and provisional * 10 >= budget * 9:
            high.append(f"按未核实的 KV 布局估计为 {_gib(provisional)}，达到预算 90%，不宜试载")
    eligible = (
        not (blocked or high or near)
        and weights is not None
        and budget is not None
        and provisional * 10 < budget * 9
        and available - provisional >= warning
        and context <= ceiling
    )
    if missing:
        high.append("未知：" + "、".join(missing))
    level = "blocked" if blocked else "high" if high else "near" if near else "ok"
    return {
        "level": level,
        "reasons": blocked + high + near,
        "applicable": applicable,
        "calibration_allowed": level == "high" and eligible,
        "budget": budget,
        "reserve": reserve,
        "weights": weights,
        "resident": resident,
        "kv_bytes": cache,
        "kv_verified": verified,
        "phases": phases,
        "peak": peak,
        "projected_peak": projection,
        "lower_bound": lower,
        "margin": margin,
        "gpu": gpu,
        "metal": metal,
        "wired": wired,
        "wired_limits": limits,
        "missing": missing,
    }


# Use a permanent trampoline so a queued dispatch callback cannot outlive
# its ctypes function pointer after a monitor has been stopped.
_pressure_handlers = {}


@ct.CFUNCTYPE(None, ct.c_void_p)
def _on_pressure(source):
    handler = _pressure_handlers.get(source)
    if handler:
        data = _darwin().dispatch_source_get_data(ct.c_void_p(source))
        level = next((_PRESSURE[b] for b in (4, 2, 1) if data & b), None)
        if level:
            handler(level)


def _subscribe(handler):
    if sys.platform != "darwin":
        return None
    try:
        lib = _darwin()
        kind = ct.c_byte.in_dll(lib, "_dispatch_source_type_memorypressure")
        lib.dispatch_get_global_queue.restype = ct.c_void_p
        lib.dispatch_source_create.restype = ct.c_void_p
        queue = lib.dispatch_get_global_queue(ct.c_long(2), ct.c_ulong(0))
        ptr = lib.dispatch_source_create(ct.byref(kind), ct.c_ulong(0), ct.c_ulong(7), ct.c_void_p(queue))
        if ptr:
            source = ct.c_void_p(ptr)
            _pressure_handlers[ptr] = handler
            lib.dispatch_set_context(source, source)
            lib.dispatch_source_set_event_handler_f(source, _on_pressure)
            lib.dispatch_resume(source)
            return source
    except (OSError, AttributeError, ValueError):
        pass
    return None


class Monitor:
    """200 ms sampler with an independent watchdog and a macOS event source.

    on_stop(level, reason) is issued before logging the sample. The caller owns
    cancellation and resource release. A warning may escalate but never resets
    the queue. Callbacks should be thread-safe and non-blocking.
    """

    def __init__(self, policy, base, on_stop, on_sample):
        self.policy = default_policy(base.get("physical")) | policy
        self.base = base
        self.on_stop = on_stop
        self.on_sample = on_sample
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._severity = 0
        self._source = None
        self._threads = []
        self._since = {}
        self._last = time.monotonic()

    def _signal(self, level, reason):
        severity = {"warning": 1, "gap": 2, "emergency": 3}[level]
        with self._lock:
            if self._done.is_set() or severity <= self._severity:
                return
            self._severity = severity
        self.on_stop(level, reason)

    def _pressure(self, level):
        if self._done.is_set():
            return
        if level == "critical":
            self._signal("emergency", "系统内存压力 critical")
        elif level == "warning":
            self._signal("warning", "系统内存压力 warning")
        self.on_sample({"source": "dispatch", "pressure": level})

    def _check_gap(self, now):
        if now - self._last > GAP:
            self._signal("gap", "内存采样中断超过 5 秒")

    def observe(self, row, now=None):
        """Process a single observation. Tests and replays can inject a clock."""
        now = time.monotonic() if now is None else now
        available = row.get("available")
        pressure = row.get("pressure")
        if pressure == "critical":
            self._signal("emergency", "系统内存压力 critical")
        elif available is not None and available < self.policy["emergency"]:
            self._signal("emergency", f"可用内存仅 {_gib(available)}")
        self._check_gap(now)
        if available is not None:
            self._last = now
        if pressure == "warning":
            self._signal("warning", "系统内存压力 warning")
        swap = row.get("swap")
        initial = self.base.get("swap")
        low = available is not None and available < self.policy["warning"]
        growth = (swap is not None and initial is not None
                  and swap - initial >= self.policy["swap_growth"])
        for condition, reason in ((low, "可用内存持续偏低"), (growth, "交换空间持续超出增量阈值")):
            if not condition:
                self._since.pop(reason, None)
            elif now - self._since.setdefault(reason, now) >= 5:
                self._signal("warning", reason + "达 5 秒")
        self.on_sample(row)

    def _run(self):
        while not self._done.is_set():
            start = time.monotonic()
            try:
                row = sample()
            except (OSError, RuntimeError, psutil.Error):
                row = {"error": "sample_failed"}
            if self._done.is_set():
                break
            row["pressure_events_supported"] = self._source is not None
            self.observe(row)
            self._done.wait(max(0, PERIOD - (time.monotonic() - start)))

    def _watchdog(self):
        while not self._done.wait(PERIOD):
            self._check_gap(time.monotonic())

    def start(self):
        if self._threads or self._done.is_set():
            raise RuntimeError("采样器不可重复启动")
        self._last = time.monotonic()
        self._source = _subscribe(self._pressure)
        for target in (self._run, self._watchdog):
            thread = threading.Thread(target=target, name="localbench-" + target.__name__, daemon=True)
            self._threads.append(thread)
            thread.start()
        return self

    def stop(self):
        self._done.set()
        if self._source:
            _pressure_handlers.pop(self._source.value, None)
            _darwin().dispatch_source_cancel(self._source)
            _darwin().dispatch_release(self._source)
            self._source = None
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=1)


def _swap_trend(rows):
    """Three consecutive rises across four adjacent one-minute medians."""
    buckets = defaultdict(list)
    for row in rows:
        if row.get("swap") is not None:
            minute = (row["ns"] - rows[0]["ns"]) // 60_000_000_000
            buckets[minute].append(row["swap"])
    medians = {k: int(statistics.median(v)) for k, v in buckets.items()}
    duration = (rows[-1]["ns"] - rows[0]["ns"]) // 60_000_000_000 if rows else 0
    verdict = False if len(medians) >= 4 and len(medians) == duration + 1 else None
    for k in medians:
        if all(k + i in medians for i in (1, 2, 3)):
            a, b, c, d = (medians[k + i] for i in range(4))
            if a < b < c < d and d - a >= GIB:
                verdict = True
                break
    return verdict, medians


def _maximum(values):
    return max((value for value in values if value is not None), default=None)


def _growth(peaks):
    """Risk hint only. Never substitute an extrapolation for a preflight."""
    observed = {str(n): v for n, v in peaks.items() if v is not None and v >= 0}
    a, b = observed.get("8192"), observed.get("32768")
    slope, projected = None, {}
    if a is not None and b is not None:
        slope = (b - a) / (32768 - 8192)
        for n in (65536, 131072):
            # Background noise can mask growth. Never predict a saving.
            projected[str(n)] = round(max(a, b) + max(0, slope) * (n - 32768))
    return {"by_context": observed, "bytes_per_token": slope, "projected_peak": projected}


def memory_growth(samples):
    """Estimate growth within one configuration and one clock session."""
    peaks = {}
    baseline_used = None
    for row in sorted(samples, key=lambda r: r["ns"]):
        phase, ctx = row.get("phase"), row.get("context")
        if row.get("physical") is None or row.get("available") is None:
            if phase == "baseline":
                baseline_used = None
            continue
        used = row["physical"] - row["available"]
        if phase == "baseline":
            baseline_used = used
        elif phase == "retrieval" and ctx and baseline_used is not None:
            peak = used - baseline_used
            peaks[ctx] = max(peaks.get(ctx, peak), peak)
    return _growth(peaks)


def _session(rows):
    rows.sort(key=lambda r: r["ns"])
    baselines = [r for r in rows if r.get("phase") == "baseline"]
    active = [r for r in rows if r.get("phase") != "baseline" and r.get("source") != "dispatch"]
    valid = [r for r in active if r.get("available") is not None]
    # Replays may deliberately thin virtual samples. Real monitors always use
    # PERIOD. Report the cadence and count only missed observations as gaps.
    cadence = active[0].get("period_s", PERIOD) if active else None
    gaps = []
    for a, b in zip(valid, valid[1:]):
        gap = (b["ns"] - a["ns"]) / 1e9
        if gap > a.get("period_s", PERIOD) * 1.5:
            gaps.append(gap)

    def used(row):
        if row.get("physical") is not None and row.get("available") is not None:
            return row["physical"] - row["available"]
        return None

    def median(values):
        present = [v for v in values if v is not None]
        return int(statistics.median(present)) if present else None

    initial = median(used(r) for r in baselines)
    phases = defaultdict(list)
    for row in active:
        phases[row.get("phase", "run")].append(used(row))
        if row.get("stage"):
            phases[row["stage"]].append(used(row))
    deltas = {}
    for phase, values in phases.items():
        high = _maximum(values)
        deltas[phase] = high - initial if high is not None and initial is not None else None
    swap = [r["swap"] for r in active if r.get("swap") is not None]
    swap_base = median(r.get("swap") for r in baselines)
    trend, minutes = _swap_trend(active)
    events = []
    previous = None
    for row in rows:
        current = row.get("pressure")
        if current and current != previous:
            if current in ("warning", "critical") or previous in ("warning", "critical"):
                events.append({"session": row.get("session"), "ns": row["ns"], "pressure": current})
            previous = current
    return {
        "session": rows[0].get("session"),
        "count": len(active),
        "period_s": cadence,
        "gaps": len(gaps),
        "max_gap_s": max(gaps, default=0),
        "missing": {k: sum(r.get(k) is None for r in active) for k in (*_FIELDS, "pressure")},
        "baseline_used": initial,
        "peak_delta": _maximum(deltas.values()),
        "phase_deltas": deltas,
        "swap_baseline": swap_base,
        "swap_growth": max(0, max(swap) - swap_base) if swap and swap_base is not None else None,
        "swap_end": swap[-1] if swap else None,
        "swap_minutes": {str(k): v for k, v in minutes.items()},
        "sustained_growth": trend,
        "pressure_events": events,
    }


def summarize(samples: list[dict]) -> dict:
    """Treat clocks independently and compare each load to its own baseline."""
    groups = defaultdict(list)
    for row in samples:
        groups[row.get("session", "")].append(row)
    sessions = []
    for rows in groups.values():
        current = []
        for row in sorted(rows, key=lambda r: r["ns"]):
            if row.get("phase") == "baseline" and current and current[-1].get("phase") != "baseline":
                sessions.append(_session(current))
                current = []
            current.append(row)
        sessions.append(_session(current))
    phases = sorted({key for s in sessions for key in s["phase_deltas"]})
    trends = [s["sustained_growth"] for s in sessions]
    return {
        "count": sum(s["count"] for s in sessions),
        "gaps": sum(s["gaps"] for s in sessions),
        "max_gap_s": max((s["max_gap_s"] for s in sessions), default=0),
        "missing": {k: sum(s["missing"][k] for s in sessions) for k in (*_FIELDS, "pressure")},
        "peak_delta": _maximum(s["peak_delta"] for s in sessions),
        "phase_deltas": {k: _maximum(s["phase_deltas"].get(k) for s in sessions) for k in phases},
        "swap_baseline": sessions[0]["swap_baseline"] if sessions else None,
        "swap_growth": _maximum(s["swap_growth"] for s in sessions),
        "swap_end": sessions[-1]["swap_end"] if sessions else None,
        "sustained_growth": True if True in trends else False if trends and None not in trends else None,
        "pressure_events": [event for s in sessions for event in s["pressure_events"]],
        "sessions": sessions,
        "memory_growth": [dict(session=session, **memory_growth(rows)) for session, rows in groups.items()],
    }
