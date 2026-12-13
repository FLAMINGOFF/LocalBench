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
from html import escape
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from localbench import community, community_api, community_review

ASSETS = HERE / "site"
CHIP = re.compile(r"Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?")
REVIEW = {"trusted", "signed", "unsigned", "legacy", "flagged", "unavailable"}


def digest(b: bytes) -> str:
    return base64.b64encode(hashlib.sha256(b).digest()).decode("ascii")


def snapshot(
    *,
    sync: bool = False,
    source: Path | None = None,
    cache=None,
    full=False,
    registry=None,
) -> dict:
    """Use the production importer in an isolated, disposable workspace."""
    if sync and source is not None:
        raise ValueError("Choose public GitHub issues or an offline preview")
    if not sync and (cache or full):
        raise ValueError("--cache and --full require --sync")
    with tempfile.TemporaryDirectory(prefix="localbench-site-") as tmp:
        result = community.board(
            Path(cache or tmp), source=source, sync=sync, full=full
        )
    decisions, metadata = community_review.load(registry or ASSETS / "registry.json")
    candidates = []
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
        candidates.append(entry)
    entries, reviews = community_review.apply(candidates, decisions)
    for entry in entries:
        if entry.get("signature") and entry["review"] in {"trusted", "signed"}:
            key = base64.b64decode(entry["signature"]["key"], validate=True)
            profiles[hashlib.sha256(key).hexdigest()].append(entry["id"])
        if entry["rank"] is not None:
            groups[entry["cohort"]].append(entry)
    stats = {
        "entries": len(entries),
        "reviewed": sum(community_api.reviewed(e, reviews) for e in entries),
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
        "catalog": community_api.catalog(entries, metadata, reviews),
        "reviews": reviews,
        "profiles": dict(profiles),
        "stats": stats,
    }


def encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )


def _discovery(out, data, css):
    """Lightweight crawlable configuration pages with links into the live board."""
    public = community_api.PUBLIC
    folder = out / "devices"
    folder.mkdir(exist_ok=True)
    paths = {""}
    index = []
    rows = {r["id"]: r for r in data["entries"]}
    for device in data["catalog"]["hardware"]:
        key = device["device_id"]
        path = f"devices/{key}.html"
        paths.add(path)
        name = escape(f"{device['chip']} · {device['memory_gib']} GiB")
        index.append(f'<a href="{key}.html">{name} ↗</a>')
        title = f"{name} benchmarks · LocalBench"
        canonical = public + path
        links = []
        for score in device["scores"]:
            row = rows[score]
            title_row = escape(f"{row['model']} · {row['quantization']} · {row['backend']}")
            value = f"{row['generation_tps']:.2f} token/s" if row["rank"] else "Unranked · 未排名"
            links.append(f'<a href="../index.html#result={score}">{title_row} · {value} ↗</a>')
        body = f'<h2>{name}</h2><p>Community reports · 社区实测</p><a href="../index.html#device={key}">Compare · 查看设备详情 ↗</a>'
        (out / path).write_text(_landing(title, canonical, body + "".join(links), css), encoding="utf8")
    for file in folder.glob("*.html"):
        if re.fullmatch(r"[0-9a-f]{64}\.html", file.name) and str(file.relative_to(out)) not in paths:
            file.unlink()
    paths.add("devices/index.html")
    heading = '<h2>Apple Silicon · 公开设备配置</h2><a href="../index.html#database">All results · 查看榜单 ↗</a>'
    (folder / "index.html").write_text(_landing(
        "Apple Silicon hardware directory · LocalBench", public + "devices/index.html",
        heading + "".join(index), css), encoding="utf8")
    urls = "".join(f"<url><loc>{public}{path}</loc></url>" for path in sorted(paths))
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls + "</urlset>\n", encoding="utf8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {public}sitemap.xml\n", encoding="utf8")


def _landing(title, canonical, body, css):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="referrer" content="no-referrer"><title>{title}</title>
<link rel="canonical" href="{canonical}"><meta property="og:title" content="{title}">
<meta name="description" content="Local language model measurements on {title}">
<style>{css}</style></head><body><main class="wrap"><section class="panel pad guideLinks">
<a class="wordmark" href="../index.html">← LocalBench</a>{body}
</section></main></body></html>"""


def build(
    out: Path, *, sync=False, source=None, cache=None, full=False, registry=None
) -> dict:
    data = snapshot(sync=sync, source=source, cache=cache, full=full, registry=registry)

    def read(name):
        return (ASSETS / name).read_text(encoding="utf8")

    # Encode the HTML-sensitive characters too. Only these fixed scripts can execute.
    inline = (
        encode(data)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    portal = (read("portal.js")
              .replace("%%MODEL%%", encode(community._MODEL.pattern))
              .replace("%%QUANT%%", encode(community._QUANT.pattern))
              .replace("%%KEYS%%", encode(sorted(community._FIELDS.union(community._MEASURED, community._PROOF)))))
    js = '"use strict";\n' + read("board.js") + "\n" + portal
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
    # Reconcile generated resources so closed issues leave no old badge or detail.
    version = out / "api" / "v2"
    written = set()
    for name, body in community_api.resources(data):
        path = version / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            (body if name.endswith(".svg") else encode(body)) + "\n", encoding="utf8"
        )
        written.add(path)
    for folder in ("pages", "filters", "profiles", "scores", "badges", "devices"):
        for path in (version / folder).rglob("*"):
            if (
                path not in written
                and path.is_file()
                and re.fullmatch(
                    r"(?:[0-9]{1,10}\.json|[a-f0-9]{64}\.(?:json|svg))", path.name
                )
            ):
                path.unlink()
    (out / ".nojekyll").touch()
    _discovery(out, data, read("board.css"))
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
    parser.add_argument(
        "--cache", type=Path, help="Dedicated incremental public issue cache"
    )
    parser.add_argument(
        "--full", action="store_true", help="Reconcile deleted or transferred issues"
    )
    parser.add_argument(
        "--registry", type=Path, help="Signed review and model metadata registry"
    )
    args = parser.parse_args()
    try:
        data = build(
            args.out,
            sync=args.sync,
            source=args.source,
            cache=args.cache,
            full=args.full,
            registry=args.registry,
        )
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    print(
        f"{args.out / 'index.html'} · {data['source']} · {len(data['entries'])} entries"
    )


if __name__ == "__main__":
    main()
