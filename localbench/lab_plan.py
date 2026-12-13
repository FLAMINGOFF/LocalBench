"""Freeze explicit user choices before running a serial matrix of experiments."""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path

from . import endpoints, tasks
from .lab_models import BACKENDS, SERVICES, discover, family, label, select

BASE_SUITES = ("performance", "math", "logic", "code", "long", "vision", "tools", "agent", "custom", "stress")
SUITES = BASE_SUITES + ("startup", "soak", "embedding", "reranker", "hallucination", "instruction",
                        "structured", "memory", "prefill", "decode", "mixed", "resident",
                        "bilingual", "contamination", "consistency", "engineering", "document",
                        "table", "chart", "rag", "audio", "video", "prefix", "reading", "culture",
                        "english", "ocr", "coding", "multitool", "conversation")
LIMITS = dict(repeat=(1, 100), context=(1024, 131072), input_tokens=(1, 65536), output_tokens=(1, 8192),
              seed=(0, 2147483647), concurrency=(1, 16), timeout=(1, 86400), warmup=(0, 5), duration=(1, 86400))
PARALLEL = {"stress", "mixed"}
BATCHED = {"performance", "prefill", "decode", "embedding"}
SPEED = {"conversation", "prefix", "performance", "stress", "startup", "soak", "prefill", "decode", "mixed", "resident"}


def discovery():
    """Only predefined loopback endpoints. Never forward an API key while probing."""
    def probe(backend):
        url = endpoints.DEFAULT_URLS.get(backend)
        try:
            models = (endpoints.list_models(backend, timeout=2, anonymous=True)
                      if url else discover(backend))
            return dict(backend=backend, models=models, url=url)
        except (ValueError, OSError, RuntimeError) as exc:
            return dict(backend=backend, models=[], url=url, error=type(exc).__name__)

    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(probe, [b for b in BACKENDS if b != "demo"]))


def _values(raw, key, default):
    if raw is None:
        return [default]
    pieces = list(dict.fromkeys(x.strip().lower() for x in raw.split(",")))
    if not 1 <= len(pieces) <= 16 or not all(pieces):
        raise ValueError("每组扫描需要 1 至 16 个非空值")
    if key == "kv":
        if set(pieces) - {"f16", "q8_0", "q4_0"}:
            raise ValueError("KV 格式只支持 f16, q8_0, q4_0")
        return pieces
    low, high = LIMITS[key]
    if any(not x.isdecimal() or not low <= int(x) <= high for x in pieces):
        raise ValueError(f"{key} 扫描范围为 {low}–{high}")
    return sorted(set(map(int, pieces)))


def _pair(text):
    backend, _, value = text.partition("=")
    if backend not in BACKENDS or not value:
        raise ValueError("对比参数请使用 BACKEND=VALUE")
    return backend, value


def _match(name):
    return family(name.rsplit("/", 1)[-1]).removesuffix("-latest")


def _targets(args):
    explicit = [_pair(s) for s in args.peer]
    urls = dict(_pair(s) for s in args.peer_url)
    if len(urls) != len(args.peer_url):
        raise ValueError("每个对照框架最多指定一个 --peer-url")
    if set(urls) - {b for b, _ in explicit} or set(urls) - set(SERVICES):
        raise ValueError("--peer-url 必须对应 --peer 指定的兼容服务")
    choices = select(args.backend, args.model, args.url, args.quant_sweep)
    targets = [(args.backend, m, args.url, False) for m in choices]
    for backend, model in explicit:
        if (backend == "demo") != (args.backend == "demo"):
            raise ValueError("不能混合合成回放与真实推理")
        targets.append((backend, select(backend, [model], urls.get(backend), False)[0], urls.get(backend), False))
    if args.auto_runtime:
        if args.backend == "demo":
            raise ValueError("从真实模型开始才能发现跨框架候选")
        keys = {_match(label(args.backend, m)) for m in choices}
        seen = {url or endpoints.DEFAULT_URLS.get(b) for b, _, url, _ in targets}
        for entry in discovery():
            b, url = entry["backend"], entry["url"]
            if b == args.backend or (url and url in seen):
                continue
            for m in entry["models"]:
                if _match(label(b, m)) in keys:
                    targets.append((b, select(b, [m], url, False)[0], url, True))
            if url:
                seen.add(url)
        if len({b for b, *_ in targets}) < 2:
            raise ValueError("没有发现同系列的其他运行框架，可用 --peer 手动映射")
    if len(targets) > 64:
        raise ValueError("最多 64 个模型或运行框架")
    return targets


def _validate(args):
    for k, (low, high) in LIMITS.items():
        if not low <= getattr(args, k) <= high:
            raise ValueError(f"--{k.replace('_', '-')} 必须在 {low} 至 {high} 之间")
    if bool(args.dataset) != ("custom" in args.suite):
        raise ValueError("--suite custom 与 --dataset 必须一起使用")
    if args.format and not args.dataset:
        raise ValueError("--format 需要 --dataset")
    if args.judge_image and "coding" not in args.suite and args.format not in ("humaneval", "mbpp", "evalplus", "livecodebench", "humaneval-plus", "mbpp-plus"):
        raise ValueError("--judge-image 仅适用于 coding、HumanEval、MBPP、EvalPlus 或 LiveCodeBench")
    if args.limit is not None and not 0 <= args.limit <= 100000:
        raise ValueError("--limit 必须非负且不超过 100000")
    if "long" in args.suite and args.output_tokens > 256:
        raise ValueError("长文评测的固定输出预留为 256，请降低输出上限")
    if not 0 <= args.temperature <= 2 or not 0 < args.top_p <= 1 or not 0 <= args.top_k <= 1000:
        raise ValueError("无效的采样参数，temperature 0–2，top-p 大于 0 且不超过 1，top-k 0–1000")
    if args.auto_concurrency and (
            not PARALLEL.intersection(args.suite) or args.concurrencies or args.concurrency < 2):
        raise ValueError("Auto concurrency needs stress or mixed with a cap >= 2 and no manual sweep")
    if args.power_pair and (args.backend == "demo" or args.backend in SERVICES):
        raise ValueError("Power pairs require a managed model with a verified digest")
    if args.batches and not BATCHED.intersection(args.suite):
        raise ValueError("--batches 需要 performance、prefill、decode 或 embedding")
    if args.input_sizes and not set(args.suite) & {"prefill", "performance", "prefix"}:
        raise ValueError("--input-sizes requires prefill, performance or prefix")
    if args.output_sizes and not set(args.suite) & {"decode", "performance"}:
        raise ValueError("--output-sizes requires decode or performance")
    if args.pass_k is not None and (not 1 <= args.pass_k <= args.repeat or not set(args.suite) & set(tasks.SUITES)):
        raise ValueError("Pass@k requires graded tasks and 1 <= k <= repeat")
    if args.judge_peer and not args.judge_model:
        raise ValueError("--judge-peer requires --judge-model")
    if len(args.judge_peer) != len(args.judge_peer_url) or len(args.judge_peer) > 4:
        raise ValueError("Use one --judge-peer-url for each of up to four additional judges")
    for peak in (args.peak_tflops, args.peak_gbps):
        if peak is not None and not (math.isfinite(peak) and 1e-6 <= peak <= 1_000_000):
            raise ValueError("Peak capacity must be in [0.000001, 1,000,000]")
    if args.judge_url and not args.judge_model:
        raise ValueError("--judge-url 需要 --judge-model")
    if args.judge_model:
        seen = set()
        for model, url in [(args.judge_model, args.judge_url), *zip(args.judge_peer, args.judge_peer_url, strict=True)]:
            key = (model, endpoints._address("openai", url))
            if key in seen:
                raise ValueError("Duplicate judge endpoint and model")
            seen.add(key)
            endpoints.Client("openai", model, url=url).close()
    if "resident" in args.suite and (args.auto_runtime or args.quant_sweep):
        raise ValueError("多模型测试需要显式指定本机服务与模型")
    if not PARALLEL.intersection(args.suite):
        if args.concurrencies:
            raise ValueError("--concurrencies 需要 --suite stress 或 mixed")
        args.concurrency = 1


def _supported(backend, args):
    suites = set(args.suite)
    if backend in ("ollama", "mlx") and (args.batches or suites & {"tools", "agent", "stress", "mixed", "memory", "prefix", "multitool", "conversation"}):
        raise ValueError("受管 MLX 与 Ollama 仅支持串行单轮文本评测")
    if backend not in (*SERVICES, "demo") and (
            args.format in ("mteb", "beir", "mmmu", "mathvista", "docvqa") or
            suites & {"vision", "embedding", "reranker", "audio", "video", "chart", "resident", "ocr"}):
        raise ValueError("音视频、图文、检索及多模型测试请使用兼容的本机服务")
    if backend in SERVICES and "startup" in suites:
        raise ValueError("冷启动测试需要受管模型，不能重启已有服务")
    if (args.kv_types or args.draft) and backend not in ("gguf", "demo"):
        raise ValueError("KV 量化与推测解码需使用受管 GGUF")
    if args.format == "bfcl" and backend in ("ollama", "mlx"):
        raise ValueError("BFCL 需要支持工具调用的后端")


@dataclass(frozen=True)
class Job:
    backend: str
    model: str
    url: str | None
    anonymous: bool
    context: int
    concurrency: int
    kv_type: str | None
    draft: str | None
    suites: tuple[str, ...]
    display: str
    input_tokens: int
    batch: int | None = None
    residents: tuple = ()
    output_tokens: int | None = None

    def variant(self):
        return dict(backend=self.backend, model=label(self.backend, self.model), context=self.context,
                    concurrency=self.concurrency, kv_type=self.kv_type,
                    draft=Path(self.draft).name if self.draft else None, input_tokens=self.input_tokens,
                    automatic_match=self.anonymous, batch=self.batch)

    def private(self):
        return asdict(self)


def plan(args):
    _validate(args)
    contexts = _values(args.contexts, "context", args.context)
    widths = _values(args.concurrencies, "concurrency", args.concurrency)
    if args.auto_concurrency:
        widths = [n for n in (1, 2, 4, 8) if n < args.concurrency] + [args.concurrency]
    batches = _values(args.batches, "concurrency", None)
    kv_types = _values(args.kv_types, "kv", None)
    drafts = [None]
    if args.draft:
        drafts.append(str(Path(args.draft).expanduser().absolute()))
    inputs = _values(args.input_sizes, "input_tokens", args.input_tokens)
    outputs = _values(args.output_sizes, "output_tokens", args.output_tokens)
    # Group only suites with identical active axes. In a mixed plan,
    # quality tasks keep their configured cap and run once per model.
    matrix = {}
    for suite in dict.fromkeys(args.suite):
        sizes = inputs if args.input_sizes and suite in ("performance", "prefill", "prefix") else [None]
        caps = outputs if args.output_sizes and suite in ("performance", "decode") else [None]
        for point in product(sizes, caps):
            matrix.setdefault(point, []).append(suite)
    targets = _targets(args)
    if "resident" in args.suite:
        if not 2 <= len(targets) <= 8 or len(set(targets)) != len(targets):
            raise ValueError("多模型测试需要 2–8 个不同的本机服务模型")
    jobs, names = [], set()
    for backend, model, url, automatic in targets:
        _supported(backend, args)
        if backend in SERVICES:
            endpoints._address(backend, url)
        for context, kv, draft, width, batch, (size, cap) in product(
                contexts, kv_types, drafts, widths, batches, matrix):
            suites = tuple(s for s in matrix[size, cap]
                           if (s in PARALLEL or width == widths[0])
                           and (s in BATCHED or batch == batches[0])
                           and (s != "resident" or targets[0][:2] == (backend, model)))
            if not suites:
                continue
            name = label(backend, model)
            if args.peer or args.auto_runtime:
                name = f"{backend} · {name}"
            parts = [name]
            if size is not None:
                parts.append(f"in {size}")
            if cap is not None:
                parts.append(f"out {cap}")
            if args.contexts:
                parts.append(f"{context} ctx")
            if args.concurrencies or args.auto_concurrency:
                parts.append(f"×{width}")
            if batch:
                parts.append(f"batch {batch}")
            if kv:
                parts.append(kv)
            if args.draft:
                parts.append("draft" if draft else "base")
            display = " · ".join(parts)
            if display in names:
                raise ValueError("模型或运行框架显示名称重复，请为不同入口指定唯一名称")
            names.add(display)
            output = cap or args.output_tokens
            reserve = max(outputs) if cap else args.output_tokens
            if suites == ("prefill",):
                reserve = 1
            target = size or (max(1, context - reserve - 32) if args.contexts else args.input_tokens)
            for suite in suites:
                requested = target if suite in SPEED else 0
                if suite == "decode":
                    requested = min(args.input_tokens if args.input_sizes else target, 128)
                limit = 1 if suite == "prefill" else output
                if suite == "conversation":
                    requested = min(target, 256) + limit + 64
                if limit >= context or requested + limit > context:
                    raise ValueError("输入和输出超出上下文预算")
            residents = tuple(targets) if "resident" in suites else ()
            jobs.append(Job(backend, model, url, automatic, context, width, kv, draft, suites, display,
                            target, batch, residents, output))
            if len(jobs) > 512:
                raise ValueError("请缩小扫描范围，单次上限 512 行")
    if sum(len(j.suites) for j in jobs) > 512:
        raise ValueError("请缩小扫描范围，单次上限 512 行")
    return jobs
