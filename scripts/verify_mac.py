"""Record live, per-device Apple Silicon evidence. Run with python3 -m scripts.verify_mac."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from pathlib import Path

from localbench import capacity, checkup, cli
from localbench import checkup_protocol as spec
from localbench import checkup_hardware as hardware
from scripts import sampling_overhead


def verify(args):
    device = capacity.device()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("This verification requires a native Apple Silicon Mac")
    if not re.fullmatch(r"Apple M[1-5](?: Pro| Max| Ultra)?", args.chip):
        raise ValueError("Pass the complete Apple chip name as shown in localbench doctor")
    if device["chip"] != args.chip or device["physical"] != args.memory_gib * (1 << 30):
        raise ValueError("Target chip or memory mismatch. No benchmark was started")
    if not args.hardware_only and not (args.backend and args.model):
        raise ValueError("Provide --backend and --model or choose --hardware-only")
    if not args.hardware_only and not spec.digest(args.reference):
        raise ValueError("A pinned SHA-256 is required")
    home = Path(os.environ.get("LOCALBENCH_HOME", "~/.localbench")).expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner = checkup.Runner()
    with cli.exclusive(home):
        with cli.signals(runner):
            data = runner.run(args)
        timing = sampling_overhead.benchmark() if data["status"] == "completed" else None
    target = args.context if args.probe_context else spec.WINDOW
    model = not args.hardware_only
    h = data.get("hardware") or {}
    measures = h.get("measured", {})
    required = ["cpu", "gpu", "copy", "attention"]
    if args.mode != "quick":
        required += ["sustained"]
    checks = {
        "target": data["chip"] == args.chip and data["physical"] == device["physical"],
        "reference": data["identity"].get("digest") == spec.digest(args.reference) if model else None,
        "hardware": (h.get("status") == "completed" and all(spec.positive(measures.get(k)) for k in required))
                    if args.hardware or args.hardware_only else None,
        "offload": spec.positive(data.get("gpu_speedup")) if args.devices else None,
        "completed": (not model or data["released"]) and data["status"] == "completed" and not data.get("probe_stopped"),
        "profile": all(m["status"] == "verified" for m in data["models"]) and bool(data["models"]) if model else None,
        "memory": checkup._ready(data["memory"]) if model else None,
        "requested_context": data["verified_context"] == target if args.probe_context else None,
        "scored": data["overall"] is not None if args.require_score and model else None,
        "hardware_scored": h.get("overall") is not None if args.require_score and h else None,
        "sampling_overhead": bool(timing and len(timing["pairs"]) == 30 and timing["passed"]),
    }
    pending = {
        "T03": "Observe process-tree egress while offline. Test MLX and Ollama separately.",
        "T07": "Observe an actual pressure event, shutdown latency and process ownership.",
        "T09": "Complete two independent schedule windows and inspect scoring and cleanup.",
        "T12": "Inspect database, exports and offline browser traffic with a unique private marker.",
    }
    return {"schema": 2, "scope": "Targeted local checks only", "checks": checks,
            "passed": all(v for v in checks.values() if v is not None),
            "manual_evidence_required": pending, "checkup": data, "T08": timing}


def matrix(paths):
    """Coverage audit only. External files have no independent attestation."""
    groups = {f"M{i}": [] for i in range(1, 6)}
    rejected = 0
    for path in paths:
        if not path.is_file() or path.stat().st_size > 2 * 1024**2:
            raise ValueError("Expected a local verification report under 2 MiB")
        report = json.loads(path.read_bytes())
        try:
            data = report["checkup"]
            hw = data["hardware"]
            name = re.fullmatch(r"Apple (M[1-5])(?: Pro| Max| Ultra)?", data["chip"])
            checks = report["checks"]
            if not (name and report["schema"] == 2 and report["passed"] is True
                    and checks["target"] is True and checks["hardware"] is True
                    and checks["sampling_overhead"] is True and checks["completed"] is True
                    and len(report["T08"]["pairs"]) == 30 and report["T08"]["passed"] is True
                    and data["synthetic"] is False and data["source"] == "local"
                    and hw["physical"] == data["physical"] and hw["status"] == "completed"
                    and hw["protocol"]["mode"] in ("standard", "pro")
                    and data["status"] == "completed"):
                raise ValueError("Insufficient evidence")
            measured = hardware.score(hw)["measured"]
            if not all(spec.positive(measured.get(k)) for k in ("cpu", "gpu", "copy", "attention", "sustained")):
                raise ValueError("Missing measurement")
            groups[name[1]].append({"chip": data["chip"], "physical": data["physical"],
                                   "mode": hw["protocol"]["mode"], "score": hw["overall"]})
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
            rejected += 1
    return {"schema": 2, "scope": "Unattested local files, hardware coverage only",
            "passed": all(groups.values()) and not rejected, "families": groups,
            "missing": [k for k, v in groups.items() if not v], "rejected": rejected}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--matrix", nargs="+", type=Path, help="Audit coverage of saved M1 through M5 reports")
    p.add_argument("--chip")
    p.add_argument("--memory-gib", type=int)
    p.add_argument("--backend", choices=spec.BACKENDS)
    p.add_argument("--model")
    p.add_argument("--reference")
    p.add_argument("--mode", choices=spec.MODES, default="standard")
    p.add_argument("--hardware", action="store_true")
    p.add_argument("--hardware-only", action="store_true")
    p.add_argument("--devices", action="store_true")
    p.add_argument("--agent-mode", choices=("auto", "native", "portable"), default="auto")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--probe-context", action="store_true")
    p.add_argument("--probe-models", action="store_true")
    p.add_argument("--context", type=int, choices=checkup.TIERS, default=32768)
    p.add_argument("--require-score", action="store_true")
    args = p.parse_args(argv)
    try:
        if args.matrix:
            if args.out.resolve() in {p.resolve() for p in args.matrix}:
                raise ValueError("Keep matrix output separate from its inputs")
            result = matrix(args.matrix)
        else:
            if not args.chip or not args.memory_gib:
                raise ValueError("Provide --chip and --memory-gib for the target")
            if args.mode == "quick" and args.require_score:
                raise ValueError("Quick mode has no overall score")
            result = verify(args)
        cli.save(args.out, cli.encode(result))
    except (RuntimeError, ValueError, OSError, RecursionError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(cli.encode(result.get("checks", result)))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
