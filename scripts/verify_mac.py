"""Record live, per-device Apple Silicon evidence. Run with python3 -m scripts.verify_mac."""
from __future__ import annotations

import argparse
import os
import platform
import re
import sys
from pathlib import Path

from localbench import capacity, checkup, cli
from localbench import checkup_protocol as spec
from scripts import sampling_overhead


def verify(args):
    device = capacity.device()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("This verification requires a native Apple Silicon Mac")
    if not re.fullmatch(r"Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?", args.chip):
        raise ValueError("Pass the complete Apple chip name as shown in localbench doctor")
    if device["chip"] != args.chip or device["physical"] != args.memory_gib * (1 << 30):
        raise ValueError("Target chip or memory mismatch. No benchmark was started")
    if not spec.digest(args.reference):
        raise ValueError("A pinned SHA-256 is required")
    home = Path(os.environ.get("LOCALBENCH_HOME", "~/.localbench")).expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner = checkup.Runner()
    with cli.exclusive(home):
        with cli.signals(runner):
            data = runner.run(args)
        timing = sampling_overhead.benchmark() if data["status"] == "completed" else None
    target = args.context if args.probe_context else spec.WINDOW
    checks = {
        "target": data["chip"] == args.chip and data["physical"] == device["physical"],
        "reference": data["identity"].get("digest") == spec.digest(args.reference),
        "completed": data["released"] and data["status"] == "completed" and not data.get("probe_stopped"),
        "profile": all(m["status"] == "verified" for m in data["models"]) and bool(data["models"]),
        "memory": checkup._ready(data["memory"]),
        "requested_context": data["verified_context"] == target if args.probe_context else None,
        "scored": data["overall"] is not None if args.require_score else None,
        "sampling_overhead": bool(timing and len(timing["pairs"]) == 30 and timing["passed"]),
    }
    pending = {
        "T03": "Observe process-tree egress while offline. Test MLX and Ollama separately.",
        "T07": "Observe an actual pressure event, shutdown latency and process ownership.",
        "T09": "Complete two independent schedule windows and inspect scoring and cleanup.",
        "T12": "Inspect database, exports and offline browser traffic with a unique private marker.",
    }
    return {"schema": 1, "scope": "Targeted local checks only", "checks": checks,
            "passed": all(v for v in checks.values() if v is not None),
            "manual_evidence_required": pending, "checkup": data, "T08": timing}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chip", required=True)
    p.add_argument("--memory-gib", type=int, required=True)
    p.add_argument("--backend", required=True, choices=spec.BACKENDS)
    p.add_argument("--model", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--probe-context", action="store_true")
    p.add_argument("--probe-models", action="store_true")
    p.add_argument("--context", type=int, choices=checkup.TIERS, default=32768)
    p.add_argument("--require-score", action="store_true")
    args = p.parse_args(argv)
    try:
        result = verify(args)
        cli.save(args.out, cli.encode(result))
    except (RuntimeError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(cli.encode(result["checks"]))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
