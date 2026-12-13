"""Versioned static score resources and an optional read-only loopback API."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.parse import parse_qsl, urlencode, urlsplit

from . import community

FIELDS = (
    "chip",
    "memory_gib",
    "model",
    "backend",
    "version",
    "quantization",
    "cohort",
    "review",
)
PUBLIC = "https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/"
RAW = "https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/"
PAGE_SIZE = 50


def device_id(row):
    """Identify a public configuration, never a particular person's Mac."""
    return hashlib.sha256(f"{row['chip']}|{row['memory_gib']}".encode()).hexdigest()


def reviewed(row, decisions):
    chain = decisions.get(row["id"])
    return bool(row["rank"] is not None and chain and chain[-1]["action"] == "reproduced")


def _rankings(entries, reviews):
    """Controlled descriptive comparisons, separate from strict per-score ranks."""
    by_axis = {axis: defaultdict(lambda: defaultdict(list))
               for axis in ("chip", "model", "quantization")}
    for r in entries:
        if r["rank"] is None:
            continue
        # Keep engine, measured token/cache pattern, workload and hardware fixed
        # for cross-model views. Never pool observations by a display name alone.
        fixed = [r[k] for k in ("version", "chip", "memory_gib", "backend", "engine_digest",
                                "generation_source", "length_digest", "workload_digest", *community._WORKLOAD)]
        label = re.sub(r"[-:.](?:[0-9]{1,2}bit|q[0-9](?:_[0-9kms]){0,2}|f16|bf16|fp16|fp8)$", "", r["model"])
        weights = (r["model"], r["model_digest"], r["quantization"])
        by_axis["chip"][r["cohort"]][device_id(r)].append(r)
        by_axis["model"][community._digest(fixed)[:16]][weights].append(r)
        by_axis["quantization"][community._digest([*fixed, label])[:16]][weights].append(r)
    result = {}
    for axis, groups in by_axis.items():
        result[axis] = {}
        for key, values in groups.items():
            rows = []
            for records in values.values():
                rows.append({
                    "count": len(records),
                    "scores": [r["id"] for r in records],
                    "reviewed": sum(reviewed(r, reviews) for r in records),
                    "median_generation_tps": median(r["generation_tps"] for r in records),
                    "median_ttft_s": median(r["ttft_s"] for r in records),
                })
            rows.sort(key=lambda r: (-r["median_generation_tps"], r["scores"][0]))
            previous = rank = None
            for index, row in enumerate(rows, 1):
                if row["median_generation_tps"] != previous:
                    previous, rank = row["median_generation_tps"], index
                row["rank"] = rank
            result[axis][key] = rows
    return result


def catalog(entries, metadata, reviews=None):
    devices = defaultdict(list)
    models = defaultdict(list)
    comparisons = defaultdict(lambda: defaultdict(list))
    for row in entries:
        hardware = (row["chip"], row["memory_gib"])
        devices[hardware].append(row)
        if row["model"] != "other":
            models[row["model"], row["model_digest"], row["quantization"]].append(row)
        if row["rank"] is not None:
            comparisons[row["cohort"]][hardware].append(row)

    def common(rows):
        return {
            "count": len(rows),
            "backends": sorted({r["backend"] for r in rows}),
            "localbench_versions": sorted({r["version"] for r in rows}),
            "scores": [r["id"] for r in rows],
        }

    hardware_rows = [
        dict(chip=chip, memory_gib=memory, device_id=device_id(group[0]), **common(group))
        for (chip, memory), group in sorted(devices.items())
    ]
    model_rows = []
    for (name, digest, quant), rows in sorted(
        models.items(), key=lambda pair: str(pair[0])
    ):
        info = metadata.get(digest, {})
        model_rows.append(
            dict(
                model=name,
                digest=digest,
                quantization=quant,
                license=info.get("license"),
                version=info.get("version"),
                issue=info.get("issue"),
                **common(rows),
            )
        )
    summaries = {}
    for cohort, by_device in comparisons.items():
        summaries[cohort] = [
            dict(
                chip=chip,
                memory_gib=memory,
                median_generation_tps=median(e["generation_tps"] for e in group),
                median_ttft_s=median(e["ttft_s"] for e in group),
                **common(group),
            )
            for (chip, memory), group in sorted(by_device.items())
        ]
    history = defaultdict(lambda: defaultdict(list))
    for row in sorted(entries, key=lambda e: (e["published"] or "", e["id"])):
        if row["rank"] is not None and row["published"]:
            history[device_id(row)][row["cohort"]].append(
                {key: row[key] for key in ("id", "published", "generation_tps", "ttft_s")}
            )
    return {"hardware": hardware_rows, "models": model_rows, "comparisons": summaries,
            "rankings": _rankings(entries, reviews or {}), "history": history}


def _page(records, page, size, link):
    total = len(records)
    count = max(1, (total + size - 1) // size)
    if not 1 <= page <= count:
        raise ValueError("page")
    offset = (page - 1) * size
    return {
        "api_version": 2,
        "total": total,
        "page": page,
        "per_page": size,
        "pages": count,
        "previous": link(page - 1) if page > 1 else None,
        "next": link(page + 1) if page < count else None,
        "entries": records[offset : offset + size],
    }


def query(data, raw):
    pairs = parse_qsl(
        raw, strict_parsing=True, keep_blank_values=True, max_num_fields=16
    )
    params = dict(pairs)
    if len(params) != len(pairs) or set(params) - {
        *FIELDS,
        "profile",
        "page",
        "per_page",
        "ranked",
    }:
        raise ValueError("filter")

    def positive(key, default, bound):
        text = params.pop(key, str(default))
        if not re.fullmatch("[1-9][0-9]{0,9}", text) or int(text) > bound:
            raise ValueError(key)
        return int(text)

    page = positive("page", 1, 2**31)
    size = positive("per_page", PAGE_SIZE, 100)
    if any(not value or len(value) > 100 for value in params.values()) or params.get(
        "ranked", "yes"
    ) not in ("yes", "no"):
        raise ValueError("value")
    ids = set(data["profiles"].get(params.get("profile"), []))
    entries = [
        r
        for r in data["entries"]
        if ("profile" not in params or r["id"] in ids)
        and all(str(r[k]) == v for k, v in params.items() if k in FIELDS)
        and (
            "ranked" not in params
            or (r["rank"] is not None) == (params["ranked"] == "yes")
        )
    ]
    return _page(
        entries,
        page,
        size,
        lambda n: "/api/v2/scores?" + urlencode(dict(params, page=n, per_page=size)),
    )


def _badge(row):
    text = (
        f"{row['generation_tps']:.2f} token/s"
        if row["rank"] is not None
        else "unranked"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="250" height="28" role="img" '
        f'aria-label="LocalBench {text}"><rect width="250" height="28" rx="6" fill="#143b39"/>'
        '<path d="M9 18v-4h4v4zm6 0V11h4v7zm6 0V8h4v10z" fill="#adf4ae"/>'
        '<g font-family="Verdana,sans-serif" font-size="12" font-weight="600">'
        '<text x="30" y="18" fill="white">LocalBench</text>'
        f'<text x="174" y="18" text-anchor="middle" fill="#adf4ae">{text}</text></g></svg>'
    )


def resources(data):
    """Yield only public API paths. File names use hashes or page numbers."""
    rows = data["entries"]
    catalog = data["catalog"]
    scope = defaultdict(lambda: defaultdict(list))
    for device in catalog["hardware"]:
        label = device_id(device)
        yield f"devices/{label}.json", {
            "api_version": 2, "device": device, "url": PUBLIC + "#device=" + label,
            "history": catalog.get("history", {}).get(label, {}),
        }
    for row in rows:
        key = row["id"]
        for name in FIELDS:
            scope[name][str(row[name])].append(key)
        yield (
            f"scores/{key}.json",
            {
                "api_version": 2,
                "entry": row,
                "device_id": device_id(row),
                "reviewed": reviewed(row, data["reviews"]),
                "alias": "Mac-" + key[:10],
                "reviews": data["reviews"].get(key, []),
                "url": PUBLIC + "#result=" + key,
                "badge": RAW + "badges/" + key + ".svg",
            },
        )
        yield f"badges/{key}.svg", _badge(row)
    for key, ids in data["profiles"].items():
        yield (
            f"profiles/{key}.json",
            {
                "api_version": 2,
                "scores": ids,
                "fingerprint": key,
                "url": PUBLIC + "#profile=" + key,
            },
        )
    filters = {}
    for name, values in scope.items():
        filters[name] = {}
        for value, ids in values.items():
            slug = hashlib.sha256(value.encode()).hexdigest()
            path = f"filters/{name}/{slug}.json"
            filters[name][value] = path
            yield path, {"api_version": 2, "field": name, "value": value, "scores": ids}
    yield "filters.json", filters
    count = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    for number in range(1, count + 1):
        yield (
            f"pages/{number}.json",
            _page(rows, number, PAGE_SIZE, lambda n: f"{n}.json"),
        )
    for key, contents in catalog.items():
        yield f"{key}.json", contents
    yield "profiles.json", data["profiles"]
    yield "reviews.json", data["reviews"]
    yield "stats.json", data["stats"]
    yield (
        "index.json",
        {
            "api_version": 2,
            "generated": data["generated"],
            "source": data["source"],
            "total": len(rows),
            "pages": count,
            "per_page": PAGE_SIZE,
            "first": "pages/1.json",
            "last": f"pages/{count}.json",
            "resources": {
                k: k + ".json"
                for k in (*catalog, "profiles", "reviews", "stats", "filters")
            },
            "score": "scores/{id}.json",
            "device": "devices/{device_id}.json",
            "profile": "profiles/{fingerprint}.json",
            "badge": "badges/{id}.svg",
        },
    )


def register(command):
    cmd = command("board-serve", "在本机提供只读的社区榜单 API")
    cmd.add_argument(
        "--root", type=Path, required=True, help="包含 api/v2 的静态站点目录"
    )
    cmd.add_argument("--port", type=int, default=8787, help="本机端口，0 表示自动选择")


def server(root: Path, port: int):
    """Load once, serve immutable public data only. No path from a request reaches disk."""
    if not 0 <= port <= 65535:
        raise ValueError("无效的 API 端口")
    base = root / "api" / "v2"
    meta = community._read(base / "index.json")
    if meta.get("api_version") != 2 or not community._integer(
        meta.get("pages"), 1, 1_000_000
    ):
        raise ValueError("需要 API v2 快照")
    data = {"profiles": community._read(base / "profiles.json"), "entries": []}
    assets = {}
    for n in range(1, meta["pages"] + 1):
        entries = community._read(base / "pages" / f"{n}.json")["entries"]
        for entry in entries:
            core = {
                k: v
                for k, v in entry.items()
                if k not in ("rank", "issue", "source", "published", "flags", "review")
            }
            if not community._valid(core) or core["v"] != 3:
                raise ValueError("快照中包含无效成绩")
        data["entries"].extend(entries)
    if len(data["entries"]) != meta.get("total") or not all(
        community._sha(key) for key in data["profiles"]
    ):
        raise ValueError("榜单快照不完整")

    def read(name):
        return community._parse((base / (name + ".json")).read_bytes())

    data.update(
        source=meta["source"],
        generated=meta["generated"],
        stats=read("stats"),
        reviews=read("reviews"),
        catalog={k: read(k) for k in ("hardware", "models", "comparisons", "history", "rankings")
                 if k in meta["resources"]},
    )
    for path, value in resources(data):
        assets["/api/v2/" + path] = (
            value if path.endswith(".svg") else community._json(value)
        ).encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if self.headers.get("Host") not in (
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            ):
                self.send_error(400)
                return
            try:
                url = urlsplit(self.path)
                if url.path == "/api/v2/scores":
                    payload = community._json(query(data, url.query)).encode()
                else:
                    payload = assets.get(url.path)
            except (ValueError, TypeError):
                self.send_error(400)
                return
            if payload is None:
                self.send_error(404)
                return
            etag = '"' + hashlib.sha256(payload).hexdigest() + '"'
            cached = etag == self.headers.get("If-None-Match")
            self.send_response(304 if cached else 200)
            self.send_header("ETag", etag)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header(
                "Content-Type",
                "image/svg+xml" if url.path.endswith(".svg") else "application/json",
            )
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD" and not cached:
                self.wfile.write(payload)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(args):
    with server(args.root, args.port) as httpd:
        url = f"http://127.0.0.1:{httpd.server_port}/api/v2/index.json"
        print(json.dumps({"url": url}) if args.json else url, flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
