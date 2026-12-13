"""Voluntary performance submissions. Only board(sync=True) accesses GitHub."""

from __future__ import annotations

import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import stat
import ssl
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

_REPO = "FLAMINGOFF/LocalBench"
_TITLE = "[LocalBench benchmark v1] "
_BODY = "<!-- localbench-v1 -->\n```json\n{}\n```"
_BACKENDS = ("mlx", "ollama", "gguf", "lmstudio", "llama.cpp", "omlx", "openai", "ollama-api")
_LIMIT = 4 << 20
_PAGE_SIZE = 50
_PAGES = 5
_WORKLOAD = ("context", "input_tokens", "output_tokens", "repeat", "warmup", "concurrency", "seed")
_STATS = ("ttft_s", "generation_tps", "total_s", "throughput_tps")
_FIELDS = {"v", "version", "model", "chip", "memory_gib", "backend", "cohort", "id",
           "suite", "status", "synthetic", *_WORKLOAD, *_STATS}
_CAVEAT = ("社区结果由用户自行报告，未经独立核验。仅在相同请求设置内按平均生成速度排名。"
           "模型、分词器、实际输出长度和运行环境可能不同。")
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
    group = _digest([fields[k] for k in ("version", *_WORKLOAD)])[:16]
    fields = dict(fields, cohort=group)
    return dict(fields, id=_digest(fields))


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _valid(entry):
    if not isinstance(entry, dict) or entry.keys() != _FIELDS:
        return False
    if not (_integer(entry["v"], 1, 1) and entry["suite"] == "performance"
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
    for key in _STATS:
        value = entry[key]
        if value is None and key == "throughput_tps":
            continue
        if type(value) not in (int, float) or not 0 < value <= 1e9 or not math.isfinite(value):
            return False
    return (entry["ttft_s"] <= entry["total_s"] and
            entry == _seal({k: v for k, v in entry.items() if k not in ("id", "cohort")}))


def _label(model):
    if not isinstance(model, str) or "://" in model or "@" in model:
        return "other"
    label = model.rsplit("/", 1)[-1].lower().removesuffix(".gguf").removeprefix("meta-")
    return label if len(label) <= 80 and _MODEL.fullmatch(label) else "other"


def _submission(report, row):
    rows = report.get("rows")
    if not isinstance(rows, list) or not _integer(row, 0, len(rows) - 1):
        raise ValueError("请按报告行号选择一条性能结果，首行为 0")
    r = rows[row]
    if (report.get("synthetic") is not False or report.get("status") != "complete"
            or r.get("suite") != "performance" or r.get("status") != "complete"
            or not _integer(r.get("errors"), 0, 0) or not _integer(r.get("count"), 1, 10**7)):
        raise ValueError("仅能分享已完成且无错误的真实性能测试")
    physical = report["device"].get("physical")
    chip = report["device"].get("chip")
    if not isinstance(chip, str) or not _CHIP.fullmatch(chip):
        chip = "Other"
    memory = round(physical / 2**30) if _integer(physical, 1, 2**46) else 0
    if report["backend"] not in ("gguf", "mlx", "ollama"):
        chip, memory = "Unknown", 0  # A client cannot attest to its server's hardware.
    stats = {}
    for name in _STATS:
        data = r["metrics"].get(name) or {}
        n, value = data.get("n"), data.get("mean")
        if value is None and name == "throughput_tps":
            stats[name] = None
            continue
        if (not _integer(n, 1, 10**7) or type(value) not in (int, float)
                or not 0 < value <= 1e9):
            raise ValueError("性能指标缺失或无效")
        stats[name] = round(float(value), 6)
    workload = {k: report["settings"][k] for k in _WORKLOAD}
    # Stress may run in the same session, but the performance suite is serial.
    # A managed GGUF worker reserves all configured slots even for serial work.
    if report["backend"] != "gguf":
        workload["concurrency"] = 1
    entry = _seal(dict(
        v=1, version=report["version"], suite="performance", status="complete", synthetic=False,
        model=_label(r.get("model")), backend=report["backend"], chip=chip, memory_gib=memory,
        **workload, **stats,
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


def export(report: dict, path: Path, *, row: int = 0) -> dict:
    """Build a local file and a draft link. Opening the link is a separate action."""
    entry = _submission(report, row)
    path = Path(path).expanduser().absolute()
    _write(path, entry)
    query = urlencode({"title": _TITLE + entry["id"][:12], "body": _BODY.format(_json(entry))})
    return dict(path=str(path), url=f"https://github.com/{_REPO}/issues/new?{query}", entry=entry)


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("社区导入仅接受本地普通文件")
        data = stream.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("社区文件不能超过 4 MiB")
    return _parse(data)


def _page(number):
    # HTTPSConnection sends no ambient credentials or proxy headers, and never
    # follows a redirect. Pagination always constructs a fresh same-origin path.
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
    conn = http.client.HTTPSConnection("api.github.com", timeout=6, **options)
    try:
        path = (f"/repos/{_REPO}/issues?state=open&sort=created&direction=desc"
                f"&per_page={_PAGE_SIZE}&page={number}")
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


def _github():
    found, rejected = {}, 0
    for number in range(1, _PAGES + 1):
        items = _page(number)
        for issue in items:
            if not isinstance(issue, dict) or "pull_request" in issue:
                continue
            title, body, num = issue.get("title"), issue.get("body"), issue.get("number")
            if not isinstance(title, str) or not title.startswith(_TITLE):
                continue
            if (not isinstance(body, str) or len(body) > 2048 or not _integer(num, 1, 2**31)
                    or issue.get("state") != "open"):
                rejected += 1
                continue
            body = body.replace("\r\n", "\n").strip()
            match = re.fullmatch(_BODY.format("([^\n]+)"), body)
            try:
                entry = _parse(match[1]) if match else None
            except ValueError:
                entry = None
            if not _valid(entry) or title != _TITLE + entry["id"][:12]:
                rejected += 1
                continue
            found.setdefault(entry["id"], dict(entry=entry, issue=num))
        if len(items) < _PAGE_SIZE:
            break
    return list(found.values()), rejected


def _imports(source):
    data = _read(source)
    if isinstance(data, dict):
        data = data.get("entries", [data.get("entry", data)])
    if not isinstance(data, list) or len(data) > 4096:
        raise ValueError("需要一条社区记录或至多 4096 条记录的数组")
    for item in data:
        # A saved board can be shared offline. Its rank and origin are untrusted.
        if isinstance(item, dict):
            item = {k: v for k, v in item.items() if k not in ("rank", "issue", "source")}
        yield item


def _rank(cache):
    combined = {e["id"]: dict(e, source="local", issue=None) for e in cache["local"]}
    for row in cache["github"]:
        entry = row["entry"]
        combined[entry["id"]] = dict(entry, source="github", issue=row["issue"])
    entries = sorted(combined.values(), key=lambda e: (e["cohort"], -e["generation_tps"], e["id"]))
    for i, entry in enumerate(entries):
        if i == 0 or entries[i-1]["cohort"] != entry["cohort"]:
            base = i
        if i == base or entries[i-1]["generation_tps"] != entry["generation_tps"]:
            rank = i - base + 1
        entry["rank"] = rank
    return entries


def board(home: Path, *, source: Path | None = None, sync: bool = False) -> dict:
    """Keep self-reports separate from lab history and never upload local entries."""
    home = Path(home)
    cache_file = home / "community-v1.json"
    public, rejected = _github() if sync else (None, 0)
    incoming = list(_imports(source)) if source is not None else []
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "community.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cache = _read(cache_file) if cache_file.exists() else dict(local=[], github=[])
        if not (isinstance(cache, dict) and cache.keys() == {"local", "github"}
                and isinstance(cache["local"], list) and all(_valid(e) for e in cache["local"])
                and isinstance(cache["github"], list)
                and all(isinstance(r, dict) and r.keys() == {"entry", "issue"} and _valid(r["entry"])
                        and _integer(r["issue"], 1, 2**31) for r in cache["github"])):
            raise ValueError("本地社区缓存校验失败")
        known = {e["id"] for e in _rank(cache)}
        local = {e["id"]: e for e in cache["local"]}
        for entry in incoming:
            if _valid(entry):
                local[entry["id"]] = entry
            else:
                rejected += 1
        cache["local"] = list(local.values())
        if public is not None:
            cache["github"] = public
        entries = _rank(cache)
        if incoming or sync:
            _write(cache_file, cache)
    return dict(entries=entries, imported=sum(e["id"] not in known for e in entries),
                rejected=rejected, synced=bool(sync), caveat=_CAVEAT)
