"""T08. Run `python3 -m scripts.sampling_overhead` from the repository root.

Only the built-in timed pipe fixture can run without monitoring. The paired
measurement includes queue and sample persistence, excluding process launch,
baseline collection, monitor setup and teardown. No weights or network needed.
"""

import contextlib
import hashlib
import json
import platform
import queue
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from localbench import __version__, capacity
from localbench.storage import Store

WORKER = """
import sys, time
print('ready', flush=True)
for _ in sys.stdin:
    for wait, event in [(0.01,'thinking'), (0.07,'first_text'), (0.2,'done')]:
        time.sleep(wait)
        print(event, flush=True)
"""
PAIRS = 30


def request(proc, store, run, base, enabled):
    samples = queue.SimpleQueue()
    monitor = capacity.Monitor({}, base, lambda *_: None, samples.put)
    if enabled:
        monitor.start()
    try:
        times = {}
        count = 0
        start = time.monotonic_ns()
        proc.stdin.write("go\n")
        proc.stdin.flush()
        for name in ("thinking", "first_text", "done"):
            if proc.stdout.readline().strip() != name:
                raise RuntimeError("管道事件顺序不一致")
            times[name] = time.monotonic_ns() - start
            while not samples.empty():
                store.sample(run, samples.get())
                count += 1
        times["total_ns"] = time.monotonic_ns() - start
        times["samples"] = count
        return times
    finally:
        monitor.stop()


def benchmark():
    base = capacity.device()
    pairs = []
    with tempfile.TemporaryDirectory() as tmp, contextlib.closing(Store(Path(tmp) / "fixture.db")) as store:
        run = store.create({"preset": "sampling", "synthetic": True}, base)
        with subprocess.Popen([sys.executable, "-I", "-c", WORKER], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            if proc.stdout.readline().strip() != "ready":
                raise RuntimeError("管道启动失败")
            for i in range(PAIRS):
                order = ("off", "on") if i % 2 == 0 else ("on", "off")
                pair = {k: request(proc, store, run, base, k == "on") for k in order}
                pair["delta_pct"] = 100 * (pair["on"]["total_ns"] / pair["off"]["total_ns"] - 1)
                pairs.append(pair)
    delta = statistics.median(p["delta_pct"] for p in pairs)
    # A buffered stream would not deliver two distinct intervals before 'done'.
    streamed = all(p[k]["done"] - p[k]["first_text"] > 100_000_000 and
                   p[k]["first_text"] - p[k]["thinking"] > 30_000_000
                   for p in pairs for k in ("on", "off"))
    observed = all(p["on"]["samples"] >= 2 and p["off"]["samples"] == 0 for p in pairs)
    return dict(
        version=__version__, python=platform.python_version(), host=base["os"], chip=base["chip"],
        fixture="synthetic pipe, fixed sleeps 10/70/200 ms", unit="ns",
        command="python3 -m scripts.sampling_overhead",
        fixture_digest=hashlib.sha256(WORKER.encode()).hexdigest(),
        expected="30 pairs, unbuffered, ≥2 samples when enabled, |median paired delta| < 1%",
        median_delta_pct=delta, streamed=streamed, observed=observed,
        passed=streamed and observed and abs(delta) < 1, pairs=pairs,
    )


if __name__ == "__main__":
    result = benchmark()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["passed"] else 1)
