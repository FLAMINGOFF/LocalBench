"""Offline workload-aware memory screening and like-for-like upgrade calculations."""
from __future__ import annotations

from collections import defaultdict
from statistics import median

from . import capacity, community

GIB = 1 << 30
# Size, bits, illustrative layers for an F16 GQA scenario (8 KV heads × 128).
SIZES = ((1.5, 4, 24), (3, 4, 28), (8, 8, 32), (14, 6, 40), (32, 4, 64),
         (70, 4, 80), (120, 4, 96))
# These are starting points and relevant diagnostics, not capability claims.
NEEDS = {
    "chat": ("日常对话与摘要", "Daily chat and summaries", 8, ("instruction", "memory")),
    "writing": ("写作与改写", "Writing and rewriting", 14, ("instruction", "structured")),
    "coding": ("编程与代码复核", "Programming and code review", 32, ("code",)),
    "reasoning": ("复杂推理", "Complex reasoning", 70, ("math", "logic")),
    "long": ("长文检索", "Long documents", 14, ("long",)),
    "vision": ("视觉理解，需视觉模型和兼容服务", "Vision with a compatible multimodal service", 8, ("vision",)),
    "rag": ("检索增强，另测向量和重排", "RAG with separate retrieval checks", 8,
            ("embedding", "reranker", "hallucination")),
    "agent": ("多步工具调用", "Agent and tool use", 32, ("tools", "agent")),
}


def budget_for(device):
    physical = device.get("physical")
    available = device.get("available")
    if not community._integer(physical, 1, 2**46):
        physical = None
    if not community._integer(available, 0, physical or 2**46):
        available = None
    reserve = capacity.default_policy(physical)["reserve"] if physical is not None else None
    budget = max(0, available - reserve) if None not in (available, reserve) else None
    ceiling = budget if budget is not None else max(0, physical - reserve) if physical else None
    pressure = device.get("pressure") in ("warning", "critical")
    return physical, available, reserve, budget, ceiling, pressure


def assess_fit(*, weights: int, context: int, device: dict, kv_bytes_per_token: int | None = None,
               slots: int = 1) -> dict:
    """Check known bytes only. Unknown KV layouts cannot establish that a model fits."""
    if (not community._integer(weights, 1, 2**46) or not community._integer(context, 1, 2**24)
            or not community._integer(slots, 1, 1024)
            or kv_bytes_per_token is not None and not community._integer(kv_bytes_per_token, 0, 2**36)):
        raise ValueError("无效的权重、上下文、KV 或并发数")
    _, _, _, budget, ceiling, pressure = budget_for(device)
    required = None if kv_bytes_per_token is None else weights + context * slots * kv_bytes_per_token
    if pressure or (ceiling is not None and (required or weights) > ceiling):
        fit = "blocked"
    elif not budget or required is None or required * 10 >= budget * 9:
        fit = "unknown"
    else:
        fit = "candidate"

    def gib(value):
        return round(value / GIB, 3) if value is not None else None

    return dict(fit=fit, weights_gib=gib(weights), required_gib=gib(required), budget_gib=gib(budget))


def estimates(device, need, context, language):
    use, use_en, preferred, suites = NEEDS[need]
    lang = ("zh", "en", "ja", "ko").index(language)
    names = {
        "chat": ("日常会話と要約", "일상 대화와 요약"),
        "writing": ("執筆と推敲", "글쓰기와 교정"),
        "coding": ("プログラミングとコードレビュー", "프로그래밍과 코드 검토"),
        "reasoning": ("複雑な推論", "복잡한 추론"),
        "long": ("長文検索", "긴 문서 검색"),
        "vision": ("画像理解には対応モデルとサービスが必要", "이미지 이해에는 호환 모델 및 서비스 필요"),
        "rag": ("検索拡張、埋め込みと再ランキングは別途確認", "검색 증강 및 임베딩과 재순위 검사"),
        "agent": ("複数段階のツール呼び出し", "다단계 도구 호출"),
    }
    title = (use, use_en, *names[need])[lang]
    results = []
    for params, bits, layers in SIZES:
        weight = int(params * 1_000_000_000 * bits / 8)
        screen = assess_fit(weights=weight, context=context, device=device,
                            kv_bytes_per_token=2 * layers * 8 * 128 * 2)
        reason = {
            "candidate": ("可先预检", "Candidate for preflight", "事前確認の候補", "사전 검사 후보"),
            "unknown": ("余量较少或未知", "Little or unknown headroom", "余裕が少ない、または不明", "여유 공간 부족 또는 불명"),
            "blocked": ("内存压力异常或超预算", "Memory pressure or over budget", "メモリ圧迫または予算超過", "메모리 압박 또는 예산 초과"),
        }[screen["fit"]][lang]
        # Retain familiar size examples across use cases without implying benchmarked quality.
        examples = {32: ("编程", "coding", "コーディング", "코딩"),
                    70: ("复杂推理", "reasoning", "複雑な推論", "추론"),
                    8: ("日常对话", "chat", "日常会話", "대화")}
        if params in examples and params != preferred:
            label = f"{title} ({examples[params][lang]})"
        else:
            label = title
        tests = ", ".join(suites)
        description = (
            f"{label}。{reason}。按 {context} 上下文与示例 F16 KV 估算，建议测 {tests}。",
            f"{label}. {reason}. Example F16 KV at {context}. Test {tests}.",
            f"{label}。{reason}。{context} トークンの F16 KV を想定。推奨テスト {tests}。",
            f"{label}. {reason}. {context} 토큰의 F16 KV 가정. 권장 테스트 {tests}.",
        )[lang]
        results.append(dict(**screen, id=f"size-{params}-q{bits}", model=f"{params}B", quantization=f"Q{bits}",
                            backend="any", source="estimate", generation_tps=None, reason=description,
                            need=need, context=context, evidence_count=0))
    return sorted(results, key=lambda r: (("candidate", "unknown", "blocked").index(r["fit"]),
                                          r["model"] != f"{preferred}B", -r["weights_gib"]))


def _efficiency(left, right):
    sources = {r["power_source"] for r in left + right}
    if len(sources) != 1 or None in sources:
        return None
    before, after = (median(1 / r["joules_per_token"] for r in rows) for rows in (left, right))
    return round((after / before - 1) * 100, 3)


def upgrades(records, chip, memory, context, cost):
    """Compare observed machines within one provenance, exact workload and engine."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in records:
        if r["comparable"] and context == r["context"]:
            groups[r["source"], r["cohort"]][r["chip"], r["memory_gib"]].append(r)
    result = []
    for group, hardware in groups.items():
        left = hardware.get((chip, memory))
        if not left:
            continue
        baseline = median(r["generation_tps"] for r in left)
        for (other, ram), right in sorted(hardware.items()):
            if (other, ram) == (chip, memory):
                continue
            speed = median(r["generation_tps"] for r in right)
            delta = speed - baseline
            result.append(dict(id=community._digest([group, chip, memory, other, ram]),
                               model=left[0]["model"], backend=left[0]["backend"],
                               quantization=left[0]["quantization"], source=group[0],
                               from_chip=chip, to_chip=other, from_memory_gib=memory, to_memory_gib=ram,
                               memory_gib_delta=ram - memory, from_count=len(left), to_count=len(right),
                               from_tps=baseline, to_tps=speed, speed_pct=round(100 * delta / baseline, 3),
                               context=context, efficiency_pct=_efficiency(left, right),
                               cost_per_tps=round(cost / delta, 3) if cost and delta > 0 else None))
    return result
