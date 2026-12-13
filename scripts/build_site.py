"""Build a self-contained LocalBench board. No local history is ever read."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from localbench import community

ASSETS = HERE / "site"
CHIP = re.compile(r"Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?")
REVIEW = {"trusted", "signed", "unsigned", "legacy", "flagged", "unavailable"}


def digest(b: bytes) -> str:
    return base64.b64encode(hashlib.sha256(b).digest()).decode("ascii")


def snapshot(*, sync: bool = False, source: Path | None = None) -> dict:
    """Use the production importer in an isolated, disposable workspace."""
    if sync and source is not None:
        raise ValueError("Choose public GitHub issues or an offline preview")
    with tempfile.TemporaryDirectory(prefix="localbench-site-") as tmp:
        result = community.board(Path(tmp), source=source, sync=sync)
    entries = []
    profiles = defaultdict(list)
    groups = defaultdict(list)
    for entry in result["entries"]:
        # The v3 importer verifies digests and signatures and recomputes ranks.
        # Never assign the client Mac's hardware to an API-only measurement.
        if (
            entry["v"] != 3
            or not CHIP.fullmatch(entry["chip"])
            or not entry["memory_gib"]
            or entry["backend"] not in ("mlx", "gguf", "ollama")
            or entry.get("review") not in REVIEW
        ):
            continue
        if sync and (entry["source"] != "github" or not entry.get("issue")):
            raise ValueError("Expected a validated GitHub issue")
        entries.append(entry)
        if entry.get("signature") and entry["review"] in {"trusted", "signed"}:
            key = base64.b64decode(entry["signature"]["key"], validate=True)
            profiles[hashlib.sha256(key).hexdigest()].append(entry["id"])
        if entry["rank"] is not None:
            groups[entry["cohort"]].append(entry)
    stats = {
        "entries": len(entries),
        "ranked": sum(map(len, groups.values())),
        "models": len({e["model"] for e in entries if e["model"] != "other"}),
        "chips": len({e["chip"] for e in entries}),
        "profiles": len(profiles),
        "cohorts": [
            {
                "cohort": cohort,
                "count": len(group),
                "median_generation_tps": median(e["generation_tps"] for e in group),
                "median_ttft_s": median(e["ttft_s"] for e in group),
            }
            for cohort, group in sorted(groups.items())
        ],
    }
    return {
        "api_version": 1,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "github" if sync else "preview" if source else "offline",
        "entries": entries,
        "profiles": dict(profiles),
        "stats": stats,
    }


def encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )


def build(out: Path, *, sync=False, source=None) -> dict:
    data = snapshot(sync=sync, source=source)

    def read(name):
        return (ASSETS / name).read_text(encoding="utf8")

    # Encode the HTML-sensitive characters too. Only these fixed scripts can execute.
    inline = (
        encode(data)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    js = '"use strict";\n' + read("board.js")
    page = (
        read("index.html")
        .replace("%%HASH%%", digest(js.encode()))
        .replace("%%CSS%%", read("board.css"))
        .replace("%%CHIP%%", read("chip.svg"))
        .replace("%%SCRIPT%%", js)
        .replace("%%SNAPSHOT%%", inline)
    )
    api = out / "api" / "v1"
    api.mkdir(parents=True, exist_ok=True)
    for name in ("scores", "stats", "profiles"):
        payload = data if name == "scores" else data[name]
        (api / f"{name}.json").write_text(encode(payload) + "\n", encoding="utf8")
    (out / ".nojekyll").touch()
    (out / "index.html").write_text(page, encoding="utf8")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", required=True, type=Path, help="Directory for the static site"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sync", action="store_true", help="Read public GitHub issues")
    mode.add_argument(
        "--source", type=Path, help="Private offline preview from a community file"
    )
    args = parser.parse_args()
    try:
        data = build(args.out, sync=args.sync, source=args.source)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    print(
        f"{args.out / 'index.html'} · {data['source']} · {len(data['entries'])} entries"
    )


if __name__ == "__main__":
    main()
