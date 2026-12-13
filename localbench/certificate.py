"""Private, reproducible hardware receipts. A matching hash is not hardware attestation."""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import html
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from . import checkup_hardware as hw
from . import checkup_reference as reference
from .checkup_protocol import fingerprint, positive

COMMANDS = frozenset({"certificate", "certificate-verify", "standard-model"})
SCHEMA = "localbench-hardware-certificate-v1"
VERIFY = "https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#verify="
MIN_PEERS = 10
MAX_SIZE = 1024 * 1024
# Exact labels from telemetry._Reader. Estimated source labels are never eligible.
POWER_SOURCES = frozenset({
    "AppleSmartBattery SystemLoad", "powermetrics CPU+GPU+ANE", "mactop system_power",
    "macmon sys_power", "macmon chip_power", "macmon all_power", "sidecar power_w",
})
INVALID = (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError)


def register(command):
    issue = command("certificate", "创建本机硬件实测凭证 / Issue a hardware receipt")
    issue.add_argument("run", help="Checkup run ID")
    issue.add_argument("--out", type=Path, help="HTML and JSON directory")
    verify = command("certificate-verify", "核验本地 JSON 或凭证 ID / Verify a file or local ID")
    verify.add_argument("file", nargs="?", type=Path)
    verify.add_argument("--id", dest="certificate_id", help="Lookup locally or require a matching ID")
    model = command("standard-model", "检查或显式下载固定模型 / Inspect or explicitly install the reference")
    model.add_argument("--path", type=Path, help="Optional local .gguf file")
    model.add_argument("--download", action="store_true", help="Download 491,400,032 bytes from Qwen on Hugging Face")


def _text(obj):
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _failure(status, *issues):
    return {"valid": False, "status": status, "issues": list(issues), "id": "", "run": "", "chip": "",
            "physical": 0, "created": "", "score": None, "grade": None, "verification_url": "", "html": None,
            "json": None, "source": "unavailable", "sample_count": 0, "cohort": "", "percentile": None}


def _grade(score):
    return next(band for threshold, band in [(90, "S"), (80, "A"), (65, "B"), (50, "C"), (0, "D")]
                if score >= threshold)


def _payload(data):
    """Recompute the six axes from the work windows, never copy a claimed score."""
    if (data.get("synthetic") is not False or data.get("source") != "local"
            or data.get("status") != "completed" or not re.fullmatch("[0-9a-f]{32}", data["run"])
            or not re.fullmatch(r"Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?", data["chip"])
            or type(data["physical"]) is not int or not 2**30 <= data["physical"] <= 2**43
            or datetime.fromisoformat(data["created"]).tzinfo is None):
        raise ValueError("invalid_origin")
    raw = data["hardware"]
    protocol = raw["protocol"]
    power = raw["power"]
    mode = protocol["mode"]
    if (mode not in ("standard", "pro") or protocol != hw.protocol(mode)
            or raw["status"] != "completed" or raw["physical"] != data["physical"]
            or set(raw["windows"]) != {"cpu", "gpu", "copy", "attention", "sustained"}):
        raise ValueError("unsupported_hardware_profile")
    if (power["source"] not in POWER_SOURCES or not positive(power["energy_j"])
            or not positive(power["coverage_pct"]) or not 99.999 <= power["coverage_pct"] <= 100
            or type(power["samples"]) is not int or power["samples"] < protocol["sustained_s"] // 2):
        raise ValueError("power_incomplete")
    measured = {"physical": data["physical"], "status": "completed", "protocol": hw.protocol(mode),
                "windows": raw["windows"],
                "power": {k: power[k] for k in ("source", "energy_j", "coverage_pct", "samples")}}
    hw.score(measured)
    score = measured["overall"]
    if (score is None or raw.get("overall") != score or raw.get("scores") != measured["scores"]
            or raw.get("measured") != measured["measured"]):
        raise ValueError("inconsistent_score")
    return {"schema": 1, "source": "local", "synthetic": False, "run": data["run"],
            "chip": data["chip"], "physical": data["physical"], "created": data["created"],
            "score": score, "grade": _grade(score), "hardware": measured}


def _cohort(payload):
    hwdata = payload["hardware"]
    return fingerprint([payload["chip"], payload["physical"], hwdata["protocol"]["fingerprint"],
                        hwdata["power"]["source"]])


def _percentile(db, payload):
    # Separate runs of the same Mac are observations, never distinct users.
    value = payload["score"]
    start = datetime.fromisoformat(payload["created"])
    cohort = _cohort(payload)
    recorded = {fingerprint(payload["hardware"]["windows"])}
    values = []
    for run, text in db.execute("SELECT run,data FROM reports WHERE status='completed' AND run<>?",
                                (payload["run"],)):
        try:
            other = json.loads(text)
            if (other.get("run") != run or other.get("chip") != payload["chip"]
                    or other.get("physical") != payload["physical"]
                    or datetime.fromisoformat(other["created"]) >= start):
                continue
            receipt = _payload(other)
            key = fingerprint(receipt["hardware"]["windows"])
            if key in recorded or _cohort(receipt) != cohort:
                continue
            recorded.add(key)
            values.append(receipt["score"])
        except INVALID:
            continue
    if len(values) < MIN_PEERS:
        return None, len(values)
    rank = sum(v < value for v in values) + 0.5 * sum(v == value for v in values)
    return round(100 * rank / len(values), 2), len(values)


def _local(db, run):
    if db is None:
        return None
    row = db.execute("SELECT data FROM reports WHERE run=? AND status='completed'", (run,)).fetchone()
    return json.loads(row[0]) if row else None


def _result(payload, identifier, source, db):
    result = _failure("complete")
    percentile, count = _percentile(db, payload) if db is not None else (None, 0)
    result.update({k: payload[k] for k in ("run", "chip", "physical", "created", "score", "grade")})
    result.update(id=identifier, valid=True, source=source, verification_url=VERIFY + identifier,
                  percentile=percentile, sample_count=count, cohort=_cohort(payload), minimum_samples=MIN_PEERS,
                  scores=payload["hardware"]["scores"], mode=payload["hardware"]["protocol"]["mode"])
    return result


def _html(result, payload):
    rows = "".join(f'<tr><td>{html.escape(s["axis"])}</td><td>{s["weight"]}%</td>'
                   f'<td>{s["value"]:.2f}</td></tr>' for s in result["scores"])
    name = html.escape(result["chip"])
    stamp = html.escape(result["created"])
    power = html.escape(payload["hardware"]["power"]["source"])
    rank = "—" if result["percentile"] is None else f'{result["percentile"]:.2f}%'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>LocalBench · {name}</title>
<style>
body{{background:#ecf4f3;color:#123435;font:16px/1.5 system-ui;margin:0}}
main{{max-width:720px;background:white;border-top:7px solid #08766b;padding:clamp(15px,5vw,46px);margin:4vh auto}}
header{{letter-spacing:.18em;color:#08766b;font-weight:750}}h1{{margin-bottom:0}}h2{{font-size:2.6rem;margin:.3em 0}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td{{text-align:right;padding:6px 3px;border-bottom:1px solid #d5e4e2}}td:first-child,th:first-child{{text-align:left}}
a{{color:#005e54}}small,code{{overflow-wrap:anywhere}}@media print{{main{{margin:0;padding:1em}}}}
</style></head><body><main><header>LOCALBENCH / HARDWARE</header>
<h1>{name} · {result["physical"] / 2**30:g} GiB</h1>
<small>{stamp} · LocalBench-Hardware-1 · {result["mode"]}</small>
<h2>{result["score"]:.2f} / 100 · {result["grade"]}</h2>
<table><thead><tr><th>实测项目 · Axis</th><th>权重 · Weight</th><th>分数 · Score</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>功耗来源 · Power source · {power}</p>
<p>本机同组历史百分位 · Earlier comparable local runs · {rank} (n = {result["sample_count"]})</p>
<p><small>本地实测。验证仅核对数据完整性与算分。设备身份未经独立认证。<br>
Local measurement. Verify the JSON for integrity and scoring. Hardware provenance is self-reported.</small></p>
<p><a href="{result["verification_url"]}" rel="noreferrer">核对文件摘要 · Check the JSON digest</a></p>
<code>SHA-256 · {result["id"]}</code></main></body></html>
"""


def _issue(db, run, out, archive):
    from .cli import save

    try:
        data = _local(db, run)
        if data is None:
            return _failure("unavailable", "completed_run_required")
        if data["run"] != run:
            return _failure("invalid", "run_mismatch")
        if not data.get("hardware"):
            return _failure("incomplete", "hardware_required")
        if data["hardware"].get("overall") is None:
            return _failure("incomplete", "six_hardware_axes_required", *data["hardware"].get("issues", []))
        if (data["hardware"].get("power") or {}).get("source") not in POWER_SOURCES:
            return _failure("incomplete", "unrecognized_power_source")
        payload = _payload(data)
    except INVALID:
        return _failure("invalid", "invalid_local_evidence")
    text = _text(payload)
    identifier = _sha(text)
    envelope = _text({"schema": SCHEMA, "id": identifier, "payload": text})
    result = _result(payload, identifier, "local", db)
    target = out or archive
    json_file = target / (identifier + ".json")
    html_file = target / (identifier + ".html")
    save(archive / json_file.name, envelope)
    if out is not None and target != archive:
        save(json_file, envelope)
    save(html_file, _html(result, payload))
    result.update(html=str(html_file.absolute()), json=str(json_file.absolute()))
    return result


def _verify(db, file, expected):
    if expected is not None and not re.fullmatch("[a-f0-9]{64}", expected):
        return _failure("invalid", "invalid_id")
    if not file:
        return _failure("unavailable", "file_or_id_required")
    try:
        if not file.is_file() or file.stat().st_size > MAX_SIZE:
            return _failure("unavailable", "file_unavailable")
        with file.open("rb") as stream:
            raw = stream.read(MAX_SIZE + 1)
        envelope = json.loads(raw)
        if (len(raw) > MAX_SIZE or set(envelope) != {"schema", "id", "payload"}
                or envelope["schema"] != SCHEMA or _text(envelope).encode() != raw):
            raise ValueError("invalid_envelope")
        text = envelope["payload"]
        identifier = _sha(text)
        if not hmac.compare_digest(identifier, envelope["id"]) or (expected and identifier != expected):
            return _failure("invalid", "digest_mismatch")
        parsed = json.loads(text)
        payload = _payload({**parsed, "status": "completed"})
        if _text(payload) != text:
            raise ValueError("inconsistent_evidence")
    except (*INVALID, OSError):
        return _failure("invalid", "invalid_evidence")
    match = False
    try:
        local = _local(db, payload["run"])
        match = bool(local and _text(_payload(local)) == text)
    except INVALID:
        pass
    result = _result(payload, identifier, "verified_local" if match else "user_submitted", db if match else None)
    result["json"] = str(file.absolute())
    return result


def handle(args, home):
    home = Path(home)
    if args.command == "standard-model":
        return reference.inspect(home, path=args.path, download=args.download)
    archive = home / "certificates"
    path = home / "checkups.sqlite3"
    ctx = (contextlib.closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True))
           if path.is_file() else contextlib.nullcontext(None))
    with ctx as db:
        if args.command == "certificate":
            return _issue(db, args.run, args.out, archive)
        if args.command == "certificate-verify":
            file = args.file
            if args.certificate_id and file is None:
                file = archive / (args.certificate_id + ".json")
            return _verify(db, file, args.certificate_id)
    raise ValueError("Unknown certificate command")
