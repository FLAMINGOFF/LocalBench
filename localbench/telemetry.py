"""Host telemetry for Lab. Independent of the memory protection sampler.

A missing sensor is not zero. Only named quantities from local, bounded reads
are returned. Never attach raw tool output, paths or environment data.
"""

from __future__ import annotations

import ctypes as ct
import itertools
import json
import math
import os
import plistlib
import re
import stat
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from xml.parsers.expat import ExpatError

import psutil

from . import capacity

_NUMERIC = (
    "external_power_w", "moe_active_experts", "moe_peak_share", "moe_used_fraction",
    "battery_pct", "cpu_pct", "gpu_pct", "memory_used_bytes", "memory_total_bytes", "memory_pct", "swap_used_bytes",
    "power_w", "temperature_c", "bandwidth_gbps", "bandwidth_pct", "speed_limit_pct",
)
_THERMAL = ("nominal", "fair", "serious", "critical")
_FIELDS = (*_NUMERIC, "thermal_state", "throttled", "memory_pressure", "bandwidth_peak_gbps")
_MAX_READ = 256 * 1024


def _number(x, low=0, high=1e18):
    if type(x) in (int, float) and low <= x <= high and math.isfinite(x):
        return x
    return None


def _peak(value):
    if type(value) is bool:
        return None
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return _number(number, .000001, 1e9)


def _put(row, source, **values):
    for key, value in values.items():
        if value is not None:
            row[key] = value
            row["sources"][key] = source


def _read(args):
    """Only fixed Apple tools, with no shell, privilege changes or prompts."""
    try:
        proc = subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"LC_ALL": "C", "PATH": "/usr/bin:/usr/sbin:/bin:/sbin"},
            timeout=.8, check=False,
        )
        if not proc.returncode and len(proc.stdout) <= 4 * 1024**2:
            return proc.stdout
    except (OSError, subprocess.SubprocessError):
        pass
    return b""


def _devices(raw):
    try:
        devices = plistlib.loads(raw)
    except (ValueError, plistlib.InvalidFileException, OverflowError, ExpatError):
        return []
    return [d for d in devices if isinstance(d, dict)] if isinstance(devices, list) else []


def _battery_load(row, raw):
    """Read the system load in mW where the battery controller exposes it."""
    for device in _devices(raw):
        data = device.get("PowerTelemetryData")
        if not isinstance(data, dict):
            continue
        mw = _number(data.get("SystemLoad"), 1, 1_000_000)
        stamp = _number(device.get("UpdateTime"))
        if mw is not None and (stamp is None or -1 <= time.time() - stamp <= 15):
            _put(row, "AppleSmartBattery SystemLoad", power_w=mw / 1000)
            if stamp is not None:
                row["power_timestamp"] = stamp
            row["limitations"].append("Battery controller power can update slower than sampling")
            return


def _gpu_load(raw):
    """IOAccelerator PerformanceStatistics reports already-normalized percentages."""
    values = []
    for device in _devices(raw):
        counters = device.get("PerformanceStatistics")
        if isinstance(counters, dict):
            pct = _number(counters.get("Device Utilization %"), high=100)
            if pct is not None:
                values.append(pct)
    # Multiple discrete GPUs cannot be combined without knowing their capacities.
    return values[0] if len(values) == 1 else None


def _thermal_state():
    """Public NSProcessInfo.thermalState without requiring a PyObjC install."""
    try:
        ct.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc = ct.CDLL("/usr/lib/libobjc.A.dylib")
        ptr = ct.c_void_p
        objc.objc_autoreleasePoolPush.restype = ptr
        objc.objc_autoreleasePoolPop.argtypes = [ptr]
        objc.objc_getClass.restype = ptr
        objc.sel_registerName.restype = ptr
        send = ct.CFUNCTYPE(ptr, ptr, ptr)(("objc_msgSend", objc))
        integer = ct.CFUNCTYPE(ct.c_long, ptr, ptr)(("objc_msgSend", objc))
        pool = objc.objc_autoreleasePoolPush()
        try:
            cls = objc.objc_getClass(b"NSProcessInfo")
            info = send(cls, objc.sel_registerName(b"processInfo"))
            if info:
                state = integer(info, objc.sel_registerName(b"thermalState"))
                if 0 <= state < len(_THERMAL):
                    return _THERMAL[state]
        finally:
            objc.objc_autoreleasePoolPop(pool)
    except (AttributeError, OSError, ValueError):
        pass
    return None


def _speed_cap(raw):
    """Display reported limits. Low frequency or a hot die alone is inconclusive."""
    caps = re.findall(rb"(?m)^\s*(?:CPU|GPU)_Speed_Limit\s*=\s*(\d+)\s*;?\s*$", raw)
    return min((int(c) for c in caps if len(c) <= 3 and int(c) <= 100), default=None)


def _powermetrics(row, raw):
    """Parse only unit-bearing, explicitly named scalar fields."""
    text = raw.decode("utf-8", "replace")

    def read(label, units):
        match = re.search(rf"(?im)^\s*{label}\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*({units})(?=\s|$)", text)
        if match:
            return float(match[1]), match[2].lower()
        return None, None

    power, unit = read(r"Combined Power \(CPU \+ GPU \+ ANE\)", "mW|W")
    if power is not None:
        _put(row, "powermetrics CPU+GPU+ANE", power_w=_number(power / (1000 if unit == "mw" else 1)))
    gpu, _ = read("GPU HW active residency", "%")
    _put(row, "powermetrics GPU HW active residency", gpu_pct=_number(gpu, high=100))
    temps = [read(f"{kind} die temperature", "C|°C")[0] for kind in ("CPU", "GPU")]
    valid = [t for t in temps if _number(t, 1, 175) is not None]
    _put(row, "powermetrics die maximum", temperature_c=max(valid, default=None))
    bw, unit = read(r"(?:DRAM|Memory) bandwidth", "GB/s|MB/s")
    if bw is not None:
        _put(row, "powermetrics DRAM", bandwidth_gbps=_number(bw / (1000 if unit == "mb/s" else 1)))
    level = re.search(r"(?im)^\s*Current pressure level:\s*(nominal|fair|serious|critical)\s*$", text)
    if level and row["thermal_state"] is None:
        _put(row, "powermetrics thermal", thermal_state=level[1].lower())


def disk_io():
    try:
        counters = psutil.disk_io_counters()
    except (OSError, RuntimeError, psutil.Error):
        return None
    if counters is not None:
        return {"read_bytes": counters.read_bytes, "write_bytes": counters.write_bytes}


def power_source(row=None):
    try:
        battery = psutil.sensors_battery()
        if battery is not None:
            if row is not None:
                _put(row, "psutil.sensors_battery", battery_pct=_number(battery.percent, high=100))
            if type(battery.power_plugged) is bool:
                return "ac" if battery.power_plugged else "battery"
    except (AttributeError, OSError, RuntimeError, psutil.Error):
        pass
    if sys.platform == "darwin":
        source = _read(["/usr/bin/pmset", "-g", "batt"])
        if b"AC Power" in source:
            return "ac"
        if b"Battery Power" in source:
            return "battery"
    return None


def _host(row, powermetrics):
    row["power_source"] = power_source(row)
    try:
        cpu = psutil.cpu_percent(interval=.05)
        _put(row, "psutil.cpu_percent", cpu_pct=_number(cpu, high=100))
    except (OSError, RuntimeError, psutil.Error):
        pass
    try:
        mem = capacity.sample()
        _put(row, "psutil.swap_memory", swap_used_bytes=_number(mem.get("swap")))
        total = mem["physical"]
        used = total - mem["available"]
        if total > 0 and 0 <= used <= total:
            _put(row, "psutil.virtual_memory", memory_used_bytes=used, memory_total_bytes=total,
                 memory_pct=100 * used / total)
        _put(row, "kern.memorystatus_vm_pressure_level", memory_pressure=mem.get("pressure"))
    except (OSError, RuntimeError, psutil.Error):
        pass
    if sys.platform == "darwin":
        _put(row, "NSProcessInfo.thermalState", thermal_state=_thermal_state())
        for group in ("IOAccelerator", "AGXAccelerator"):
            raw = _read(["/usr/sbin/ioreg", "-a", "-r", "-c", group, "-d", "1"])
            _put(row, f"{group} Device Utilization %", gpu_pct=_gpu_load(raw))
            if row["gpu_pct"] is not None:
                break
        limit = _speed_cap(_read(["/usr/bin/pmset", "-g", "therm"]))
        if limit is not None:
            _put(row, "pmset speed limit", speed_limit_pct=limit, throttled=limit < 100)
        if powermetrics:
            raw = _read(["/usr/bin/powermetrics", "-n", "1", "-i", "100",
                         "--samplers", "cpu_power,gpu_power,thermal"])
            _powermetrics(row, raw)
            if row["power_w"] is None:
                row["limitations"].append("powermetrics unavailable, denied or missing combined power")
        if row["power_w"] is None:
            _battery_load(row, _read(["/usr/sbin/ioreg", "-a", "-r", "-c", "AppleSmartBattery", "-d", "1"]))
    elif sys.platform.startswith("linux"):
        try:
            sensors = psutil.sensors_temperatures()
            readings = [entry.current for device in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "x86_pkg_temp")
                        for entry in sensors.get(device, []) if _number(entry.current, 1, 175) is not None]
            _put(row, "psutil CPU sensors max", temperature_c=max(readings, default=None))
        except (OSError, RuntimeError, AttributeError, psutil.Error):
            pass


def _stamp(value):
    if isinstance(value, str):
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError("time zone required")
        return dt.timestamp()
    if _number(value) is None:
        raise ValueError("invalid sample timestamp")
    return value


def _sidecar(path):
    """Read a current JSON record, a one-element array or the last JSONL line."""
    if not os.path.isabs(path):
        raise ValueError("absolute path required")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("regular file required")
        raw = os.pread(fd, _MAX_READ, max(0, info.st_size - _MAX_READ)).strip()
    finally:
        os.close(fd)
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = json.loads(raw.rsplit(b"\n", 1)[-1])
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        raise TypeError("expected one sample")
    stamp = _stamp(data.get("timestamp"))
    if not -1 <= time.time() - stamp <= 3:
        raise ValueError("stale or future sample")
    return stamp, data


def _external(row, obj, stamp):
    """Use only explicit meter calibration and router dispatch counters."""
    meter = obj.get("external_meter")
    if isinstance(meter, dict):
        values = [_number(meter.get(k), *limits) for k, limits in (
            ("watts", (0, 100000)), ("gain", (.1, 10)), ("offset_w", (-1000, 1000)),
            ("uncertainty_pct", (0, 100)))]
        try:
            date = _stamp(meter.get("calibrated_at"))
        except (ValueError, TypeError, OverflowError, OSError):
            date = None
        if (None not in values and date is not None and 0 <= stamp - date <= 365 * 86400
                and meter.get("scope") in ("wall", "dc", "device")):
            raw, gain, offset, uncertainty = values
            watts = raw * gain + offset
            if 0 <= watts <= 100000:
                _put(row, "external meter", external_power_w=watts)
                row["external_timestamp"] = stamp
                row["calibration"] = dict(scope=meter["scope"], gain=gain, offset_w=offset,
                                          calibrated_at=date, uncertainty_pct=uncertainty)
        if "calibration" not in row:
            row["limitations"].append("External meter missing valid calibration")
    moe = obj.get("moe")
    if isinstance(moe, dict):
        counts, tokens = moe.get("dispatches"), moe.get("tokens")
        if (type(tokens) is int and 1 <= tokens < 2**40 and isinstance(counts, list)
                and 2 <= len(counts) <= 4096 and all(type(c) is int and 0 <= c <= tokens for c in counts)
                and sum(counts) >= tokens):
            _put(row, "sidecar router counts", moe_active_experts=sum(counts) / tokens,
                 moe_peak_share=max(counts) / sum(counts), moe_used_fraction=sum(c > 0 for c in counts) / len(counts))
            row["moe_experts"] = len(counts)
        else:
            row["limitations"].append("Invalid router dispatch counters")


def _meter_summary(samples, stats):
    meters = [s for s in samples if s.get("calibration")]
    if not meters:
        return None
    calibration = meters[0]["calibration"]
    if any(s["calibration"] != calibration for s in meters):
        stats["external_power_w"].update(mean=None, min=None, max=None)
        return {"consistent": False}
    return dict(calibration, consistent=True)


def _pressure(samples):
    start = next((s["swap_used_bytes"] for s in samples if s.get("swap_used_bytes") is not None), None)
    for s in samples:
        current = s.get("swap_used_bytes")
        delta = current - start if current is not None else None
        if s.get("memory_pressure") in ("warning", "critical") or (delta or 0) >= 64 * 1024**2:
            return dict(elapsed_s=s["elapsed_s"], swap_growth_bytes=delta, memory_pressure=s.get("memory_pressure"),
                        memory_used_bytes=s.get("memory_used_bytes"))
    return None


def host_memory():
    try:
        sample = psutil.virtual_memory()
        return sample.total - sample.available
    except (OSError, psutil.Error):
        return None


def _supplement(row, data, previous):
    """Whitelist sensor fields. Do not retain sidecar paths or free-form labels."""
    stamp, obj = data
    if previous and stamp < previous[0]:
        raise ValueError("sample clock regressed")
    if not previous or stamp > previous[0]:
        _external(row, obj, stamp)
    status = obj.get("thermal_state")
    if isinstance(status, str):
        status = status.lower()
        if status == "normal":
            status = "nominal"
        if status in _THERMAL and row["thermal_state"] is None:
            _put(row, "sidecar thermal state", thermal_state=status)
    if type(obj.get("throttled")) is bool and row["throttled"] is None:
        _put(row, "sidecar speed limit", throttled=obj["throttled"])
    if isinstance(obj.get("soc_metrics"), dict):
        sensors = obj["soc_metrics"]
        # mactop can also emit a power-model estimate depending on SoC/OS.
        bw = _number(sensors.get("dram_bw_combined_gbs"))
        if bw is not None:
            _put(row, "mactop DRAM (possibly estimated)", bandwidth_gbps=bw)
            row["limitations"].append("mactop DRAM may be estimated from power or rate histograms")
        _put(row, "mactop system_power", power_w=_number(sensors.get("system_power"), .000001))
        _put(row, "mactop SoC temperature", temperature_c=_number(sensors.get("soc_temp"), 1, 175))
        if row["gpu_pct"] is None:
            _put(row, "mactop GPU", gpu_pct=_number(obj.get("gpu_usage"), high=100))
    elif isinstance(obj.get("temp"), dict):
        for key in ("sys_power", "chip_power", "all_power"):
            watts = _number(obj.get(key), .000001)
            if watts is not None:
                _put(row, f"macmon {key}", power_w=watts)
                break
        temps = [obj["temp"].get(k) for k in ("cpu_temp_avg", "gpu_temp_avg")]
        valid = [v for v in temps if _number(v, 1, 175) is not None]
        _put(row, "macmon max(CPU avg,GPU avg)", temperature_c=max(valid, default=None))
        gpu = _number(obj.get("gpu_active_ratio"), high=1)
        if gpu is not None and row["gpu_pct"] is None:
            _put(row, "macmon GPU active residency", gpu_pct=gpu * 100)
    else:
        _put(row, "sidecar power_w", power_w=_number(obj.get("power_w")))
        _put(row, "sidecar temperature_c", temperature_c=_number(obj.get("temperature_c"), 1, 175))
        _put(row, "sidecar GPU", gpu_pct=_number(obj.get("gpu_pct"), high=100))
        bw = _number(obj.get("bandwidth_gbps"))
        if bw is not None:
            _put(row, "sidecar DRAM GB/s", bandwidth_gbps=bw)
        elif previous and 0 < stamp - previous[0] <= 3:
            keys = ("dram_read_bytes", "dram_write_bytes")
            last = previous[1]
            if (all(type(d.get(k)) is int and 0 <= d[k] < 2**64 for d in (obj, last) for k in keys)
                    and all(obj[k] >= last[k] for k in keys)):
                delta = sum(obj[k] - last[k] for k in keys)
                _put(row, "sidecar DRAM byte deltas", bandwidth_gbps=delta / (stamp - previous[0]) / 1e9)
    _put(row, "sidecar reference", bandwidth_peak_gbps=_peak(obj.get("bandwidth_peak_gbps")))
    if row["sources"].get("power_w", "").startswith(("macmon", "mactop", "sidecar")):
        row["power_timestamp"] = stamp


class _Reader:
    def __init__(self, *, bandwidth_peak_gbps=None, sidecar=None, powermetrics=None):
        self.sidecar = os.getenv("LOCALBENCH_TELEMETRY_FILE") if sidecar is None else sidecar
        self.powermetrics = os.getenv("LOCALBENCH_POWERMETRICS") == "1" if powermetrics is None else powermetrics
        peak = os.getenv("LOCALBENCH_BANDWIDTH_PEAK_GBPS") if bandwidth_peak_gbps is None else bandwidth_peak_gbps
        self.peak = _peak(peak)
        if bandwidth_peak_gbps is not None and self.peak is None:
            raise ValueError("Invalid bandwidth reference in decimal GB/s")
        self.invalid_peak = peak is not None and self.peak is None
        self.previous = None

    def read(self):
        row = dict.fromkeys(_FIELDS)
        row.update(elapsed_s=0.0, sources={}, limitations=[])
        if self.invalid_peak:
            row["limitations"].append("Invalid LOCALBENCH_BANDWIDTH_PEAK_GBPS reference")
        _host(row, self.powermetrics)
        if self.sidecar:
            try:
                data = _sidecar(self.sidecar)
                _supplement(row, data, self.previous)
                # Keep only the two counters needed to compute the next delta.
                self.previous = (data[0], {k: data[1].get(k) for k in ("dram_read_bytes", "dram_write_bytes")})
            except (OSError, ValueError, TypeError, OverflowError, RecursionError):
                row["limitations"].append("Sidecar missing, malformed, stale or not a regular local file")
        _put(row, "configured reference", bandwidth_peak_gbps=self.peak)
        if row["bandwidth_gbps"] is not None and row["bandwidth_peak_gbps"]:
            ratio = row["bandwidth_gbps"] / row["bandwidth_peak_gbps"] * 100
            if ratio > 100:
                row["limitations"].append("Bandwidth exceeds the supplied reference, check its units")
            _put(row, "GB/s divided by reference", bandwidth_pct=ratio)
        missing = [key for key in _FIELDS if row[key] is None]
        if missing:
            row["limitations"].append("Unavailable: " + ", ".join(missing))
        return row


def snapshot(**options):
    """Read one OS sample. No counters are inferred from model throughput."""
    return _Reader(**options).read()


def memory_trend(samples):
    """Host-level growth under load. Positive drift alone cannot prove a leak."""
    memory = [(s["elapsed_s"], s["memory_used_bytes"]) for s in samples
              if _number(s.get("memory_used_bytes")) is not None]
    swap = [s["swap_used_bytes"] for s in samples if _number(s.get("swap_used_bytes")) is not None]
    result = {}
    if len(swap) >= 2:
        result["swap_growth_bytes"] = max(swap) - swap[0]
    if len(memory) >= 5 and memory[-1][0] - memory[0][0] >= 30:
        elapsed, used = zip(*memory, strict=True)
        result["memory_slope_bytes_s"] = statistics.linear_regression(elapsed, used).slope
        span = max(1, len(used) // 5)
        result["memory_drift_bytes"] = statistics.median(used[-span:]) - statistics.median(used[:span])
    return result


def summarize(samples, completion_tokens=None, *, interval=1.0, duration_s=None):
    """Integrate adjacent, same-source observations on the monotonic clock."""
    duration = duration_s if duration_s is not None else (samples[-1]["elapsed_s"] if samples else 0)
    stats, sources = {}, {}
    for key in _NUMERIC:
        values = [s[key] for s in samples if _number(s.get(key)) is not None]
        stats[key] = {"n": len(values), "mean": statistics.fmean(values) if values else None,
                      "min": min(values, default=None), "max": max(values, default=None)}
    for key in _FIELDS:
        providers = {s.get("sources", {}).get(key) for s in samples}
        providers.discard(None)
        if providers:
            sources[key] = ", ".join(sorted(providers))
    notes = {note for s in samples for note in s.get("limitations", [])}
    power_sources = {s.get("sources", {}).get("power_w") for s in samples if s.get("power_w") is not None}
    energy = covered = 0.0
    if len(power_sources) > 1:
        stats["power_w"].update(mean=None, min=None, max=None)
        notes.add("Power source changed. Energy across different scopes cannot be combined.")
    else:
        for a, b in itertools.pairwise(samples):
            dt = b["elapsed_s"] - a["elapsed_s"]
            if not 0 < dt <= 2 * interval:
                continue
            if _number(a.get("power_w")) is None or _number(b.get("power_w")) is None:
                continue
            if a.get("power_timestamp") is not None and b.get("power_timestamp") == a["power_timestamp"]:
                continue
            energy += (a["power_w"] + b["power_w"]) * dt / 2
            covered += dt
        # Use a zero-order hold for at most one final sampling period. Never
        # project from a single observation or across an internal gap.
        if samples and covered and math.isclose(covered, samples[-1]["elapsed_s"], abs_tol=1e-9):
            tail = duration - samples[-1]["elapsed_s"]
            if 0 < tail <= interval:
                energy += samples[-1]["power_w"] * tail
                covered += tail
                notes.add("Last power reading held through the final partial period")
    coverage = min(100.0, covered * 100 / duration) if duration > 0 else 0.0
    tokens = completion_tokens if type(completion_tokens) is int and completion_tokens > 0 else None
    per_token = None
    if covered and math.isclose(coverage, 100.0, abs_tol=1e-6):
        if tokens:
            per_token = energy / tokens
        else:
            notes.add("Missing or zero completion token count")
    else:
        notes.add("J/token requires continuous power data from at least two distinct readings")
    if covered:
        notes.add("Energy includes other activity within the measured power domain")
    levels = [s["thermal_state"] for s in samples if s.get("thermal_state") in _THERMAL]
    flags = [s.get("throttled") for s in samples]
    peaks = {s.get("bandwidth_peak_gbps") for s in samples if s.get("bandwidth_peak_gbps") is not None}
    if len(peaks) > 1:
        stats["bandwidth_pct"].update(mean=None, min=None, max=None)
        notes.add("Bandwidth reference changed. Percentages have different denominators.")
    return {
        "power_source": (samples[0].get("power_source") if samples and
                         all(s.get("power_source") == samples[0].get("power_source") for s in samples) else None),
        "pressure_onset": _pressure(samples),
        "external_meter": _meter_summary(samples, stats),
        "trend": memory_trend(samples),
        "samples": samples, "count": len(samples), "duration_s": duration, "interval_s": interval,
        "stats": stats, "energy_j": energy if covered else None, "energy_coverage_pct": coverage,
        "completion_tokens": tokens, "joules_per_token": per_token,
        "throttled": True if True in flags else False if flags and None not in flags else None,
        "thermal_state": max(levels, key=_THERMAL.index, default=None),
        "bandwidth_peak_gbps": next(iter(peaks)) if len(peaks) == 1 else None,
        "sources": sources, "limitations": sorted(notes),
    }


class Monitor:
    """One monitor per measurement window. The callback should be nonblocking."""

    def __init__(self, emit=None, interval=1.0, **options):
        if _number(interval, .05, 3600) is None:
            raise ValueError("Telemetry interval must be in [0.05, 3600] seconds")
        self.interval = interval
        self._reader = _Reader(**options)
        self._emit = emit
        self._stop = threading.Event()
        self._samples = []
        self._notes = set()
        self._lock = threading.Lock()
        self._thread = None
        self._origin = self._end = self._wall_start = self._wall_end = None

    def _sample(self):
        try:
            sample = self._reader.read()
        except (OSError, ValueError, TypeError, RuntimeError, ArithmeticError, psutil.Error):
            # Diagnostics must not tear down a benchmark or expose tool output.
            sample = dict.fromkeys(_FIELDS)
            sample.update(sources={}, limitations=["Telemetry sensor read failed"])
        if self._stop.is_set():
            return
        now = time.monotonic()
        if self._origin is None:
            self._origin = now
        sample["elapsed_s"] = now - self._origin
        if sample.get("power_timestamp") is not None:
            sample["power_elapsed_s"] = sample["elapsed_s"] + sample["power_timestamp"] - time.time()
        with self._lock:
            self._samples.append(sample)
        if self._emit:
            try:
                self._emit({**sample, "sources": dict(sample["sources"]), "limitations": list(sample["limitations"])})
            except (OSError, RuntimeError, ValueError, TypeError):
                with self._lock:
                    self._notes.add("Live telemetry callback failed")

    def _loop(self):
        due = self._origin + self.interval
        while not self._stop.wait(max(0, due - time.monotonic())):
            self._sample()
            due += self.interval
            if due <= time.monotonic():
                due = time.monotonic() + self.interval

    def start(self):
        if self._origin is not None or self._stop.is_set():
            raise RuntimeError("Telemetry monitor cannot be restarted")
        self._sample()
        self._wall_start = time.time()
        self._thread = threading.Thread(target=self._loop, name="localbench-telemetry", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if not self._stop.is_set():
            self._end = time.monotonic()
            self._wall_end = time.time()
            self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def phase_power(self, call):
        """Split a serial request at its first observed output event, including reasoning."""
        start, first, end = (call.get(k) for k in ("_start", "_boundary", "_end"))
        if self._origin is None or None in (start, first, end) or not start <= first <= end:
            return {}
        result = {}
        with self._lock:
            recent = []
            for sample in reversed(self._samples):
                if sample["elapsed_s"] + self._origin < start:
                    break
                recent.append(sample)
        for phase, a, b in (("prefill", start, first), ("decode", first, end)):
            readings, sources = {}, set()
            for sample in reversed(recent):
                stamp = self._origin + sample.get("power_elapsed_s", sample["elapsed_s"])
                watts = _number(sample.get("power_w"))
                source = sample.get("sources", {}).get("power_w")
                if a <= stamp < b and watts is not None and source:
                    readings[sample.get("power_timestamp", stamp)] = watts
                    sources.add(source)
            if len(sources) == 1 and len(readings) >= 2:
                result[phase + "_power_w"] = statistics.fmean(readings.values())
        return result

    def summary(self, completion_tokens=None):
        with self._lock:
            rows = list(self._samples)
            notes = sorted(self._notes)
        elapsed = (self._end or time.monotonic()) - self._origin if self._origin is not None else 0
        result = summarize(rows, completion_tokens, interval=self.interval, duration_s=max(0, elapsed))
        if self._wall_end is not None and self._wall_start is not None:
            result["clock_drift_s"] = self._wall_end - self._wall_start - elapsed
        result["limitations"].extend(notes)
        return result
