"""Small, fixed on-device workloads. No downloads or inferred scores for absent measurements."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import capacity, telemetry
from .checkup_protocol import fingerprint, positive

# SHA-256 over little-endian FP32 input, up and down matrices in that order.
NETWORK = "91824e8311a0ecef8fe2697c6574943121bebc65b9ddd2dcca481a894e3a4f47"
NATIVE = "LB-FFN-1"
COPY_BYTES = 64 << 20
DURATIONS = {"quick": (1, 0), "standard": (3, 60), "pro": (5, 300)}
WEIGHTS = {"cpu": 20, "gpu": 25, "memory": 15, "attention": 15, "energy": 15, "sustained": 10}
TARGETS = {"cpu": 100_000, "gpu": 300_000, "copy": 150, "memory_gib": 64, "attention": 1500,
           "joules_per_row": 0.00005, "speed_cv": 0.30}


def protocol(mode):
    seconds, sustained = DURATIONS[mode]
    profile = {
        "id": "LocalBench-Hardware-1", "network": NATIVE, "network_digest": NETWORK,
        "shape": [64, 512, 2048, 512], "activation": "relu", "precision": "FP32",
        "attention": [32768, 256], "copy_bytes": COPY_BYTES, "mode": mode, "seconds": seconds,
        "sustained_s": sustained, "weights_pct": dict(WEIGHTS), "targets": dict(TARGETS),
    }
    return {**profile, "fingerprint": fingerprint(profile)}


def _tool():
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None
    path = Path(os.getenv("LOCALBENCH_HARDWARE_TOOL") or
                Path(sys.executable).resolve().parents[2] / "localbench-hardware")
    if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
        return path
    return None


def _copy(seconds, checkpoint):
    source = ctypes.create_string_buffer(COPY_BYTES)
    target = ctypes.create_string_buffer(COPY_BYTES)
    ctypes.memset(source, 0x6A, COPY_BYTES)
    ctypes.memmove(target, source, COPY_BYTES)
    windows = []
    for _ in range(seconds):
        start = time.monotonic_ns()
        elapsed = count = 0
        while elapsed < 1_000_000_000:
            checkpoint()
            ctypes.memmove(target, source, COPY_BYTES)
            count += 1
            elapsed = time.monotonic_ns() - start
        if target[-1] != b"j" or target[0] != b"j":
            raise ValueError("transfer_failed")
        windows.append({"operations": count, "elapsed_ns": elapsed})
    return windows


def _native(executable, phase, seconds, checkpoint, progress):
    deadline = time.monotonic() + seconds + 30
    with tempfile.TemporaryDirectory(prefix="localbench-hardware-") as scratch, subprocess.Popen(
        [str(executable), phase, str(seconds)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, start_new_session=True, env={"TMPDIR": scratch, "PATH": "/usr/bin:/bin"}
    ) as child:
        try:
            tick = 0
            while True:
                checkpoint()
                if time.monotonic() > deadline:
                    raise TimeoutError()
                try:
                    output, _ = child.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    tick += 1
                    if tick % 4 == 0:
                        progress(phase, completed=min(seconds, tick // 4), total=seconds)
            if child.returncode or len(output) > 65536:
                raise ValueError("helper_failed")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    result = json.loads(output)
    if (not isinstance(result, dict) or result.get("protocol") != NATIVE or result.get("phase") != phase
            or result.get("digest") != NETWORK):
        raise ValueError("reference_mismatch")
    return result["windows"]


def _rates(windows, phase, seconds):
    if not isinstance(windows, list) or len(windows) != seconds or not seconds:
        raise ValueError("sampling_incomplete")
    rates = []
    for row in windows:
        if not isinstance(row, dict) or set(row) != {"operations", "elapsed_ns"}:
            raise ValueError("malformed_window")
        count, elapsed = row["operations"], row["elapsed_ns"]
        if (type(count) is not int or not 0 < count <= 10**8 or type(elapsed) is not int
                or not 10**9 <= elapsed <= 3 * 10**9):
            raise ValueError("invalid_window")
        units = 2 * COPY_BYTES / 1e9 if phase == "copy" else 1 if phase in ("attention", "ane") else 64
        rates.append(count * units * 1e9 / elapsed)
    return rates


def score(data):
    mode = data["protocol"]["mode"]
    if data["protocol"] != protocol(mode):
        raise ValueError("hardware_protocol_mismatch")
    results = dict.fromkeys(WEIGHTS)
    measured = {}
    for phase in ("cpu", "gpu", "attention", "copy", "sustained"):
        if phase not in data["windows"]:
            continue
        seconds = DURATIONS[mode][phase == "sustained"]
        rates = _rates(data["windows"][phase], phase, seconds)
        measured[phase] = statistics.median(rates)
        if phase == "sustained":
            count = sum(item["operations"] for item in data["windows"][phase]) * 64
            cv = statistics.pstdev(rates) / statistics.mean(rates)
            retention = statistics.median(rates[-10:]) / statistics.median(rates[:10])
            measured.update(speed_cv=cv, retained_pct=100 * retention)
            results[phase] = 100 * min(1, retention) * max(0, 1 - cv / TARGETS["speed_cv"])
            power = data.get("power") or {}
            if (positive(power.get("energy_j")) and power.get("source")
                    and power.get("coverage_pct", 0) >= 99.999 and power.get("samples", 0) >= 2):
                measured["joules_per_row"] = power["energy_j"] / count
                results["energy"] = 100 * min(1, TARGETS["joules_per_row"] / measured["joules_per_row"])
        elif phase == "copy":
            if positive(data.get("physical")):
                size = data["physical"] / (1 << 30)
                results["memory"] = (40 * min(1, size / TARGETS["memory_gib"])
                                     + 60 * min(1, measured[phase] / TARGETS["copy"]))
        else:
            results[phase] = 100 * min(1, measured[phase] / TARGETS[phase])
    data["measured"] = measured
    data["scores"] = [{"axis": k, "weight": WEIGHTS[k], "value": None if v is None else round(v, 2)}
                      for k, v in results.items()]
    data["overall"] = None
    if all(v is not None for v in results.values()) and data.get("status") == "completed":
        data["overall"] = round(sum(results[k] * w for k, w in WEIGHTS.items()) / 100, 2)
    return data


def run(host, mode, check, progress, *, ane=False):
    data = {"protocol": protocol(mode), "physical": host.get("physical"), "windows": {}, "issues": [],
            "status": "blocked", "power": None}
    executable = _tool()
    if ane:
        data["coreml"] = {"target": "cpuAndNeuralEngine", "dispatch_verified": False,
                          "status": "unavailable", "rows_per_s": None}
    policy = capacity.default_policy(host.get("physical"))
    data["required_available"] = policy["reserve"] + (512 << 20)
    data["available"] = host.get("available")
    if (host.get("pressure") in ("warning", "critical") or not host.get("available")
            or host["available"] < data["required_available"]):
        data["issues"].append("memory_guard")
        return score(data)
    halt = threading.Event()

    def stop(reason):
        data["issues"].append(reason)
        halt.set()

    def observe(sample):
        if sample.get("thermal_state") in ("critical", "serious"):
            stop("thermal_guard")

    def checkpoint():
        check()
        if halt.is_set():
            raise InterruptedError("hardware_guard")

    seconds, sustained = DURATIONS[mode]
    if not executable:
        data["issues"].append("native_helper_unavailable")
    guard = capacity.Monitor(policy, host, lambda level, _: stop("memory_guard"), lambda _: None)
    guard.start()
    try:
        phases = ["copy", "cpu", "gpu", "attention", "sustained"]
        if ane:
            phases.append("ane")
        for phase in phases:
            checkpoint()
            if phase != "copy" and not executable:
                continue
            if phase == "sustained" and (not sustained or "gpu" not in data["windows"]):
                continue
            duration = sustained if phase == "sustained" else seconds
            progress(phase, total=duration)
            try:
                with telemetry.Monitor(emit=observe) as meter:
                    checkpoint()
                    if phase == "copy":
                        windows = _copy(duration, checkpoint)
                    else:
                        windows = _native(executable, phase, duration, checkpoint, progress)
                checkpoint()
                rates = _rates(windows, phase, duration)
                if phase == "ane":
                    data["coreml"].update(status="targeted", rows_per_s=statistics.median(rates), windows=windows)
                    continue
                data["windows"][phase] = windows
                if phase == "sustained":
                    stats = meter.summary()
                    data["power"] = {"source": stats["sources"].get("power_w"),
                                     "mean_w": stats["stats"]["power_w"]["mean"],
                                     "energy_j": stats["energy_j"], "coverage_pct": stats["energy_coverage_pct"],
                                     "samples": stats["count"], "throttled": stats["throttled"]}
                    if not stats["sources"].get("power_w") or stats["energy_coverage_pct"] < 99.999:
                        data["issues"].append("power_incomplete")
            except InterruptedError:
                raise
            except (OSError, ValueError, KeyError, TypeError, MemoryError, OverflowError):
                data["issues"].append(phase + "_failed")
        checkpoint()
        data["status"] = "completed" if data["windows"] else "blocked"
    except InterruptedError:
        data["status"] = "blocked" if halt.is_set() else "stopped"
    finally:
        guard.stop()
    return score(data)


def compare(current, other):
    """A user-file comparison is a private, unverified reference, never a leaderboard row."""
    result = {"source": "external_unverified", "changes": [], "issues": []}
    if (not isinstance(other, dict) or other.get("synthetic") is not False
            or other.get("source") != "local" or other.get("status") != "completed"
            or not isinstance(other.get("chip"), str) or len(other["chip"]) > 100):
        raise ValueError("Invalid local checkup reference")
    result["chip"] = other["chip"]
    result["physical"] = other.get("physical") if positive(other.get("physical")) else None

    def add(key, before, after):
        if positive(before) and positive(after):
            percent = (after / before - 1) * 100
            if math.isfinite(percent):
                result["changes"].append({"metric": key, "before": before, "after": after,
                                          "change": round(percent, 2), "unit": "%"})

    if current.get("hardware"):
        base = other.get("hardware")
        target = current["hardware"]
        if (isinstance(base, dict) and base.get("status") == target.get("status") == "completed"
                and base.get("protocol") == target["protocol"] and base.get("physical") == other.get("physical")):
            before = score(base)["measured"]
            for key, value in target["measured"].items():
                if key == "joules_per_row" and (base["power"]["source"] != target["power"]["source"]):
                    continue
                add(key, before.get(key), value)
        else:
            result["issues"].append("hardware_mismatch")
    if current.get("identity"):
        if (current["status"] == "completed" and current.get("fingerprint") == other.get("fingerprint")
                and current["identity"] == other.get("identity") and current["protocol"] == other.get("protocol")):
            from .checkup_protocol import evaluate
            evaluate(other)
            if current["fingerprint"] == other["fingerprint"]:
                for key in ("generation_tps", "ttft_s"):
                    if all(any(s["axis"] == "inference" and s["value"] is not None for s in item["scores"])
                           for item in (current, other)):
                        add(key, other.get(key), current.get(key))
        else:
            result["issues"].append("model_mismatch")
    return result


def read_reference(path):
    if not path.is_file() or path.stat().st_size > 2 * 1024**2:
        raise ValueError("Expected a local checkup JSON under 2 MiB")
    with path.open("rb") as stream:
        raw = stream.read(2 * 1024**2 + 1)
    if len(raw) > 2 * 1024**2:
        raise ValueError("Checkup JSON exceeds 2 MiB")
    try:
        payload = json.loads(raw)
    except (RecursionError, ValueError):
        raise ValueError("Invalid local checkup JSON") from None
    if isinstance(payload, dict):
        return payload.get("checkup", payload)
    raise ValueError("Invalid local checkup JSON")
