"""Voluntary performance submissions. Only explicit sync and submit use a network."""

from __future__ import annotations

from collections import defaultdict
import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import stat
import statistics
import ssl
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from . import community_proof

_REPO = "FLAMINGOFF/LocalBench"
_TITLE = "[LocalBench benchmark v{}] "
_BODY = "<!-- localbench-v{} -->\n```json\n{}\n```"
_BACKENDS = ("mlx", "ollama", "gguf", "lmstudio", "llama.cpp", "omlx", "openai", "ollama-api")
_LIMIT = 4 << 20
_PAGE_SIZE = 50
_WORKLOAD = ("context", "input_tokens", "output_tokens", "repeat", "warmup", "concurrency", "seed")
_STATS = ("ttft_s", "generation_tps", "total_s", "throughput_tps")
_FIELDS = {"v", "version", "model", "chip", "memory_gib", "backend", "cohort", "id",
           "suite", "status", "synthetic", *_WORKLOAD, *_STATS}
_MEASURED = ("sample_count", "actual_input_tokens", "actual_output_tokens", "generation_source",
             "quantization", "workload_digest", "length_digest")
_PROOF = ("model_digest", "engine_digest", "evidence_digest", "signature", "joules_per_token", "power_source")
_CAVEAT = ("社区数据为用户自报。v3 仅对身份和负载匹配的完整成绩排名。签名只证明签名者和内容一致，"
           "不证明跑分真实。旧版、证据不足或待复核的成绩仅展示。")
_QUANT = re.compile(r"(?:I?Q(?:[1-9]|1[0-6])(?:_[0-9KMSLXN]{1,3}){0,2}|BF16|FP8|F16|F32|unknown)")
# Only known family and size/variant tokens can cross the privacy boundary.
# A basename alone could still identify a user or a proprietary project.
_MODEL = re.compile(
    r"(?:qwen|llama|gemma|gpt-oss|deepseek|mistral|mixtral|ministral|devstral|phi|glm|"
    r"kimi|nemotron|granite|falcon|command-r|olmo|yi|internlm|smollm|starcoder|"
    r"codestral|gpt|claude|gemini|other)(?:-?[0-9]{1,2}(?:\.[0-9]{1,2})?)?"
    r"(?:[-:.](?:[0-9]{1,4}(?:\.[0-9]{1,2})?[bm]|[0-9]{1,2}bit|[arvk][0-9]{1,3}b?|"
    r"q[0-9](?:_[0-9kms]){0,2}|f16|bf16|fp16|fp8|instruct|coder|chat|base|moe|"
    r"distill|llama|qwen|vl|mini|small|medium|large|flash|pro|plus|latest|thinking)){0,6}"
)
_CHIP = re.compile(r"Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?|Other|Unknown")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _parse(raw):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError
        return data

    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("社区数据不是有效的 JSON 或包含重复字段") from None


def _seal(fields):
    keys = ("version", *_WORKLOAD)
    if fields["v"] >= 2:
        keys += ("v", "backend", "model", *_MEASURED)
    if fields["v"] >= 3:
        keys += ("model_digest", "engine_digest")
    group = _digest([fields[k] for k in keys])[:16]
    fields = dict(fields, cohort=group)
    return dict(fields, id=_digest({k: v for k, v in fields.items() if k != "signature"}))


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _sha(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def _valid_measurements(entry):
    if (not _integer(entry["sample_count"], 1, 100) or entry["sample_count"] != entry["repeat"]
            or not 1024 <= entry["context"] <= 131072 or entry["output_tokens"] > 8192
            or entry["concurrency"] > (16 if entry["backend"] == "gguf" else 1)
            or entry["warmup"] > 5 or entry["seed"] > 2**31 - 1
            or not isinstance(entry["quantization"], str) or not _QUANT.fullmatch(entry["quantization"])
            or entry["generation_source"] not in ("native", "server", "estimated", "mixed", "unknown")):
        return False
    for key in ("workload_digest", "length_digest"):
        if entry[key] is not None and not _sha(entry[key]):
            return False
    for key in ("actual_input_tokens", "actual_output_tokens"):
        value = entry[key]
        if value is None:
            if entry["length_digest"] is not None:
                return False
        elif type(value) not in (int, float) or not 0 < value <= 2**24:
            return False
    return entry["input_tokens"] + entry["output_tokens"] <= entry["context"]


def _valid(entry):
    if not isinstance(entry, dict) or not _integer(entry.get("v"), 1, 3):
        return False
    if entry.keys() != (_FIELDS, _FIELDS.union(_MEASURED), _FIELDS.union(_MEASURED, _PROOF))[entry["v"] - 1]:
        return False
    if not (entry["suite"] == "performance"
            and entry["status"] == "complete" and entry["synthetic"] is False
            and entry["backend"] in _BACKENDS):
        return False
    if not all(isinstance(entry[k], str) and len(entry[k]) <= 80
               for k in ("model", "chip", "version", "id", "cohort")):
        return False
    if not (_MODEL.fullmatch(entry["model"]) and _CHIP.fullmatch(entry["chip"])
            and re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){2}", entry["version"])
            and _integer(entry["memory_gib"], 0, 65536)):
        return False
    if not all(_integer(entry[k], 0 if k in ("warmup", "seed") else 1,
                        2**32 - 1 if k == "seed" else 2**24) for k in _WORKLOAD):
        return False
    if (entry["repeat"] > 10000 or entry["warmup"] > 10000 or entry["concurrency"] > 1024
            or max(entry["input_tokens"], entry["output_tokens"]) > entry["context"]):
        return False
    if entry["v"] >= 2 and not _valid_measurements(entry):
        return False
    for key in _STATS:
        value = entry[key]
        if value is None and key == "throughput_tps":
            continue
        if type(value) not in (int, float) or not 0 < value <= 1e9 or not math.isfinite(value):
            return False
    if entry["v"] == 3:
        for k in ("model_digest", "engine_digest", "evidence_digest", "power_source"):
            if entry[k] is not None and not _sha(entry[k]):
                return False
        energy = entry["joules_per_token"]
        if ((energy is None) != (entry["power_source"] is None)
                or (energy is not None and (type(energy) not in (int, float) or not 0 < energy <= 1e8))):
            return False
        if entry["backend"] not in ("gguf", "mlx", "ollama") and (entry["chip"], entry["memory_gib"]) != ("Unknown", 0):
            return False
        if community_proof.verify(entry) == "invalid":
            return False
    return (entry["ttft_s"] <= entry["total_s"] and
            entry == _seal({k: v for k, v in entry.items() if k not in ("id", "cohort")}))


def _label(model):
    if not isinstance(model, str) or "://" in model or "@" in model:
        return "other"
    label = model.rsplit("/", 1)[-1].lower().removesuffix(".gguf").removeprefix("meta-")
    return label if len(label) <= 80 and _MODEL.fullmatch(label) else "other"


def _quantization(row):
    identity = row.get("identity") or {}
    quant = identity.get("quantization")
    if isinstance(quant, str) and _QUANT.fullmatch(quant.upper()):
        return quant.upper()
    bits = identity.get("bits")
    if not bits and isinstance(quant, dict):
        bits = quant.get("bits")
    return f"Q{bits}" if _integer(bits, 1, 16) else "unknown"


def _observations(row, workload):
    repeat = workload["repeat"]
    samples = row.get("samples", [])
    if samples and (len(samples) != repeat or any(
            s.get("status") != "ok" or s.get("repeat") != index or len(s.get("calls", [])) != 1
            for index, s in enumerate(samples, 1))):
        raise ValueError("性能测试缺少完整的逐轮测量")
    calls = [s["calls"][0] for s in samples]
    sources = {c.get("generation_source") for c in calls}
    source = next(iter(sources)) if len(sources) == 1 else "mixed" if sources else "unknown"
    if source not in ("native", "server", "estimated", "mixed"):
        source = "unknown"
    digests = [s.get("digest") for s in samples]
    prompt_digest = _digest(digests) if digests and all(map(_sha, digests)) else None
    lengths = []
    for key in ("prompt_tokens", "completion_tokens"):
        values = [c.get(key) for c in calls]
        lengths.append(values if values and all(_integer(n, 1, 2**24) for n in values) else None)
    observed = [round(statistics.fmean(v), 6) if v else None for v in lengths]
    # Equal means can conceal different per-request lengths and cache hits.
    cache = [c.get("cache_hits") for c in calls]
    consistent = all(lengths) and all(
        n + m <= workload["context"] and m <= workload["output_tokens"]
        and (hits is None or _integer(hits, 0, n))
        for n, m, hits in zip(*lengths, cache))
    digest = _digest([*lengths, cache]) if consistent else None
    return dict(sample_count=repeat, generation_source=source, quantization=_quantization(row),
                actual_input_tokens=observed[0], actual_output_tokens=observed[1],
                workload_digest=prompt_digest, length_digest=digest)


def _identity(row, settings):
    identity = row.get("identity") or {}
    model = identity.get("digest")
    engine, version = identity.get("engine"), identity.get("version")
    binary = identity.get("binary_digest")
    if not isinstance(version, str) or version.lower() in ("", "unknown", "none", "-"):
        version = None
    if not _sha(binary):
        binary = None
    model_hash = engine_hash = None
    if _sha(model):
        # Only a domain-separated fingerprint leaves the machine, never metadata or paths.
        model_hash = _digest(["model-v3", model, *[identity.get(k) for k in (
            "manifest_digest", "revision", "template", "tokenizer", "quantization_family", "group_size")]])
    if isinstance(engine, str) and engine.lower() not in ("", "unknown", "-") and (version or binary):
        sampling = [float(settings.get("temperature", 0)), float(settings.get("top_p", 1)),
                    settings.get("top_k", 0), settings.get("think", False)]
        engine_hash = _digest(["engine-v3", engine, version, binary, identity.get("mlx_version"),
                               identity.get("cache_policy"), (row.get("variant") or {}).get("batch"), sampling])
    return model_hash, engine_hash


def _evidence(row, stats):
    calls = [s["calls"][0] for s in row.get("samples", [])]
    if not calls:
        return None
    series = []
    for name in ("generation_tps", "total_s", "ttft_s"):
        values = [c.get(name) for c in calls]
        if not all(type(v) in (int, float) and 0 < v <= 1e9 for v in values):
            return None
        if round(statistics.fmean(values), 6) != stats[name]:
            raise ValueError("逐轮数据与报告均值不一致")
        series.append(values)
    return _digest(series)


def _energy(row):
    telemetry = row.get("telemetry") or {}
    power = (telemetry.get("sources") or {}).get("power_w")
    energy = telemetry.get("joules_per_token")
    if (isinstance(power, str) and power and ", " not in power and power != "sidecar power_w"
            and telemetry.get("energy_coverage_pct", 0) >= 99.999999
            and type(energy) in (int, float) and 0 < energy <= 1e8):
        return energy, _digest(power)
    return None, None


def _flags(entry):
    """Conservative triage for measurements needing human review."""
    if entry["v"] != 3:
        return []
    flags = []
    if entry["generation_tps"] > 100000 or entry["total_s"] < 0.0001:
        flags.append("extreme_rate")
    tokens = entry["actual_output_tokens"]
    if tokens and tokens >= 16 and entry["generation_tps"] * entry["total_s"] < (tokens - 1) * 0.1:
        flags.append("timing_mismatch")
    return flags


def comparable(entry, *, local=False):
    """Only identified, unflagged v3 observations inform cross-run comparisons."""
    return bool(entry["v"] == 3 and (local or entry["model"] != "other")
                and entry["model_digest"] and entry["engine_digest"] and entry["evidence_digest"]
                and entry["quantization"] != "unknown" and entry["chip"].startswith("Apple M")
                and entry["memory_gib"] and entry["backend"] in ("mlx", "gguf", "ollama")
                and entry["generation_source"] in ("native", "server")
                and entry["length_digest"] and entry["workload_digest"]
                and entry["actual_input_tokens"] + entry["actual_output_tokens"] <= entry["context"]
                and entry["actual_output_tokens"] <= entry["output_tokens"]
                and not _flags(entry) and not entry.get("flags")
                and community_proof.verify(entry) not in ("invalid", "unavailable"))


def measurement(report, row, *, publishing=False):
    """Extract the safe performance fields shared by public and local views."""
    rows = report.get("rows")
    if not isinstance(rows, list) or not _integer(row, 0, len(rows) - 1):
        raise ValueError("请按报告行号选择一条性能结果，首行为 0")
    r = rows[row]
    variant = r.get("variant") or {}
    if publishing and (variant.get("kv_type") or variant.get("draft")
                       or report["settings"].get("kv_types") or report["settings"].get("speculative")):
        raise ValueError("社区榜单暂不接受自定义 KV 或推测解码设置")
    backend = variant.get("backend", report["backend"])
    repeat = report["settings"]["repeat"]
    if (report.get("synthetic") is not False or report.get("status") != "complete"
            or r.get("suite") != "performance" or r.get("status") != "complete"
            or not _integer(r.get("errors"), 0, 0) or not _integer(repeat, 1, 100)
            or not _integer(r.get("count"), repeat, repeat)):
        raise ValueError("仅能分享已完成且无错误的真实性能测试")
    physical = report["device"].get("physical")
    chip = report["device"].get("chip")
    if not isinstance(chip, str) or not _CHIP.fullmatch(chip):
        chip = "Other"
    memory = round(physical / 2**30) if _integer(physical, 1, 2**46) else 0
    if backend not in ("gguf", "mlx", "ollama"):
        chip, memory = "Unknown", 0  # A client cannot attest to its server's hardware.
    stats = {}
    for name in _STATS:
        data = r["metrics"].get(name) or {}
        n, value = data.get("n"), data.get("mean")
        if name == "throughput_tps" and (value is None or not _integer(n, repeat, repeat)):
            stats[name] = None
            continue
        if (not _integer(n, repeat, repeat) or type(value) not in (int, float)
                or not 0 < value <= 1e9):
            raise ValueError("每轮都需要有效的生成速度、首段等待和总耗时")
        stats[name] = round(float(value), 6)
    workload = {k: variant.get(k, report["settings"][k]) for k in _WORKLOAD}
    # Stress may run in the same session, but the performance suite is serial.
    # A managed GGUF worker reserves all configured slots even for serial work.
    if backend != "gguf":
        workload["concurrency"] = 1
    observations = _observations(r, workload)
    model_hash, engine_hash = _identity(r, report["settings"])
    energy, power = _energy(r)
    entry = _seal(dict(
        model_digest=model_hash, engine_digest=engine_hash, evidence_digest=_evidence(r, stats),
        signature=None, joules_per_token=energy, power_source=power,
        v=3, version=report["version"], suite="performance", status="complete", synthetic=False,
        model=_label(variant.get("model", r.get("model"))), backend=backend, chip=chip, memory_gib=memory,
        **workload, **stats, **observations,
    ))
    if not _valid(entry):
        raise ValueError("报告缺少可核验的性能参数")
    return entry


def _write(path, obj):
    data = _json(obj) + "\n"
    if len(data) > _LIMIT:
        raise ValueError("社区数据超出 4 MiB 上限")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def export(report: dict, path: Path, *, row: int = 0, sign_key: Path | None = None) -> dict:
    """Build a local file and a draft link. Opening the link is a separate action."""
    entry = measurement(report, row, publishing=True)
    path = Path(path).expanduser().absolute()
    if sign_key is not None:
        key = Path(sign_key).expanduser()
        if path.resolve() == key.resolve() or (path.exists() and path.samefile(key)):
            raise ValueError("成绩文件与签名私钥必须分开保存")
        entry["signature"] = community_proof.sign(key, entry["id"])
    _write(path, entry)
    query = urlencode({"title": _TITLE.format(entry["v"]) + entry["id"][:12],
                       "body": _BODY.format(entry["v"], _json(entry))})
    return dict(path=str(path), url=f"https://github.com/{_REPO}/issues/new?{query}", entry=entry)


def _read_bytes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("社区导入仅接受本地普通文件")
        data = stream.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("社区文件不能超过 4 MiB")
    return data


def _read(path):
    return _parse(_read_bytes(path))


def _https(host, timeout):
    options = {}
    if sys.platform == "darwin":
        # The relocatable OpenSSL build cannot assume a Homebrew CA file.
        # Use the system keychain for this single connection in the bundled CLI.
        try:
            import truststore
        except ImportError:
            pass  # Source install with Python's standard certificate store.
        else:
            options["context"] = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return http.client.HTTPSConnection(host, timeout=timeout, **options)


def _page(number, *, since=None):
    # HTTPSConnection sends no ambient credentials or proxy headers, and never
    # follows a redirect. Pagination always constructs a fresh same-origin path.
    conn = _https("api.github.com", 6)
    try:
        query = {"state": "all", "sort": "updated", "direction": "asc", "per_page": _PAGE_SIZE}
        if since:
            query["since"] = since
        path = f"/repos/{_REPO}/issues?{urlencode(query)}&page={number}"
        headers = {"User-Agent": "LocalBench", "Accept": "application/vnd.github+json"}
        # Do not borrow GH_TOKEN, Git credentials or model API keys.
        token = os.environ.get("LOCALBENCH_COMMUNITY_TOKEN")
        if token:
            if not re.fullmatch(r"[!-~]{1,8192}", token):
                raise RuntimeError("社区只读凭据格式无效")
            headers["Authorization"] = "Bearer " + token
        conn.request("GET", path, headers=headers)
        with conn.getresponse() as response:
            if response.status != 200:
                if response.status == 429 or (response.status == 403 and response.getheader("X-RateLimit-Remaining") == "0"):
                    raise RuntimeError("GitHub 读取次数已达上限，请稍后重试。本地榜单已保留。")
                raise RuntimeError(f"GitHub 社区请求失败，HTTP {response.status}")
            data = response.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise RuntimeError("GitHub 响应超过上限")
            page = _parse(data)
            if not isinstance(page, list) or len(page) > _PAGE_SIZE:
                raise RuntimeError("GitHub 社区响应格式异常")
            return page
    except (OSError, http.client.HTTPException, ValueError):
        raise RuntimeError("GitHub 社区读取失败，保留本地记录") from None
    finally:
        conn.close()


def _submission(entry):
    if (not _valid(entry) or entry["v"] != 3 or not entry["chip"].startswith("Apple M")
            or not entry["memory_gib"] or community_proof.verify(entry) == "unavailable"
            or _flags(entry)):
        raise ValueError("仅支持已验证的 Apple 芯片 v3 社区成绩，请先核对导出的 JSON")
    return {"title": _TITLE.format(3) + entry["id"][:12], "body": _BODY.format(3, _json(entry))}


def submit(path, *, acknowledge_public_account=False, relay=None):
    """Send exactly one consented entry. No network retry or ambient credentials."""
    from .community_api import PUBLIC
    if acknowledge_public_account is not True:
        raise ValueError("请先核对公开内容。GitHub 议题会公开账号及成绩，需 --acknowledge-public-account")
    entry = _read(Path(path).expanduser())
    payload = _submission(entry)
    headers = {"User-Agent": "LocalBench", "Content-Type": "application/json"}
    if relay is None:
        token = os.environ.get("LOCALBENCH_SUBMISSION_TOKEN", "")
        if not re.fullmatch(r"[!-~]{1,8192}", token):
            raise ValueError("需单独设置 LOCALBENCH_SUBMISSION_TOKEN 才可公开发布")
        host, target = "api.github.com", f"/repos/{_REPO}/issues"
        headers["Authorization"] = "Bearer " + token
    else:
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?/v1/submissions", relay):
            raise ValueError("请指定可信的 HTTPS 地址 https://HOST/v1/submissions")
        host, target = relay.split("/")[2], "/v1/submissions"
        payload = entry
    conn = _https(host, 15)
    try:
        conn.request("POST", target, body=_json(payload).encode(), headers=headers)
        with conn.getresponse() as response:
            if response.status not in ((201,) if relay is None else (202, 409)):
                raise RuntimeError(f"提交失败，HTTP {response.status}。请先核对发布状态。")
            raw = response.read(_LIMIT + 1)
            data = _parse(raw) if len(raw) <= _LIMIT else None
            if not isinstance(data, dict):
                raise ValueError
            if relay is None:
                number = data.get("number")
                if not _integer(number, 1, 2**31):
                    raise ValueError
                status, url = "submitted", f"https://github.com/{_REPO}/issues/{number}"
            else:
                if data.get("id") != entry["id"]:
                    raise ValueError
                number = url = None
                status = "queued" if response.status == 202 else "duplicate"
            return dict(id=entry["id"], issue=number, url=url, status=status,
                        result_url=PUBLIC + "#result=" + entry["id"])
    except (OSError, http.client.HTTPException, ValueError):
        raise RuntimeError("无法确认提交结果。请先核对发布状态，避免重复提交。") from None
    finally:
        conn.close()


def _imports(source):
    data = _read(source)
    if isinstance(data, dict):
        data = data.get("entries", [data.get("entry", data)])
    if not isinstance(data, list) or len(data) > 4096:
        raise ValueError("需要一条社区记录或至多 4096 条记录的数组")
    for item in data:
        # A saved board can be shared offline. Its rank and origin are untrusted.
        if isinstance(item, dict):
            item = {k: v for k, v in item.items() if k not in ("rank", "issue", "source", "published", "flags", "review")}
        yield item


def _published(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))


def _trust(entry):
    return {"signed": 2, "trusted": 3, "unavailable": 1}.get(community_proof.verify(entry), 0)


def _rank(cache):
    combined = {e["id"]: dict(e, source="local", issue=None, published=None) for e in cache["local"]}
    for row in cache["github"]:
        entry = row["entry"]
        previous = combined.get(entry["id"])
        if previous is None or _trust(entry) >= _trust(previous):
            combined[entry["id"]] = dict(entry, source="github", issue=row["issue"], published=row.get("published"))
    entries = sorted(combined.values(), key=lambda e: (e["cohort"], -e["generation_tps"], e["id"]))
    groups = defaultdict(list)
    # Keep the earliest eligible public issue for identical timing evidence.
    # Changing non-timing fields must not buy another vote in the same cohort.
    seen = set()
    for entry in sorted(entries, key=lambda r: (r["issue"] or 2**32, r["id"])):
        entry.update(flags=_flags(entry), review=community_proof.verify(entry), rank=None)
        if comparable(entry):
            proof = (entry["cohort"], entry["chip"], entry["memory_gib"], entry["evidence_digest"])
            if proof in seen:
                entry["flags"].append("duplicate_evidence")
                continue
            seen.add(proof)
            groups[entry["cohort"], entry["chip"], entry["memory_gib"]].append(entry)
    # A large difference between chips is expected. Only screen repeated measurements
    # of the same chip, RAM and cohort. Never promote a flagged result as a winner.
    for rows in groups.values():
        if len(rows) >= 5:
            middle = statistics.median(e["generation_tps"] for e in rows)
            for e in rows:
                if not middle / 5 <= e["generation_tps"] <= middle * 5:
                    e["flags"].append("cohort_outlier")
    counts, ranks, previous = defaultdict(int), {}, {}
    for entry in entries:
        if entry["flags"]:
            entry["review"] = "flagged"
        if not comparable(entry):
            continue
        cohort = entry["cohort"]
        counts[cohort] += 1
        if previous.get(cohort) != entry["generation_tps"]:
            ranks[cohort] = counts[cohort]
        entry["rank"] = ranks[cohort]
        previous[cohort] = entry["generation_tps"]
    return entries


def board(home: Path, *, source: Path | None = None, sync: bool = False, full: bool = False) -> dict:
    """Keep self-reports separate from lab history and never upload local entries."""
    home = Path(home)
    cache_file = home / "community-v1.json"
    from . import community_sync
    rejected = 0
    incoming = list(_imports(source)) if source is not None else []
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "community.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cache = _read(cache_file) if cache_file.exists() else dict(local=[], github=[])
        if not (isinstance(cache, dict) and cache.keys() == {"local", "github"}
                and isinstance(cache["local"], list) and all(_valid(e) for e in cache["local"])
                and isinstance(cache["github"], list)
                and all(isinstance(r, dict) and r.keys() in ({"entry", "issue"}, {"entry", "issue", "published"})
                        and (r.get("published") is None or _published(r["published"])) and _valid(r["entry"])
                        and _integer(r["issue"], 1, 2**31) for r in cache["github"])):
            raise ValueError("本地社区缓存校验失败")
        previous, _ = community_sync.records(home)
        if previous is None:
            previous = cache["github"]
        known = {e["id"] for e in cache["local"]} | {r["entry"]["id"] for r in previous}
        public, info = community_sync.records(home, sync=True, full=full) if sync else (previous, {})
        rejected += info.get("rejected", 0)
        local = {e["id"]: e for e in cache["local"]}
        for entry in incoming:
            if _valid(entry):
                if entry["id"] not in local or _trust(entry) > _trust(local[entry["id"]]):
                    local[entry["id"]] = entry
            else:
                rejected += 1
        cache["local"] = list(local.values())
        entries = _rank(dict(local=cache["local"], github=public))
        if sync:
            cache["github"] = []
        if incoming or sync:
            _write(cache_file, cache)
    return dict(entries=entries, imported=sum(e["id"] not in known for e in entries),
                rejected=rejected, synced=bool(sync), sync_info=info, caveat=_CAVEAT)
