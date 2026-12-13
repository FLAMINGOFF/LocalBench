"""Small bilingual retrieval benchmark for local vector and ranking endpoints."""

from __future__ import annotations

import hashlib
import json
import math
import random

# Each query has one answer passage and one same-topic distractor. All twelve
# passages compete on every query, with the same ordering for every model.
_CASES = (
    (
        "How can I keep fresh basil usable through winter?",
        "Chop the basil leaves and freeze them in an ice tray with a little olive oil.",
        "Basil seedlings thrive in a warm spot with several hours of direct sun.",
    ),
    (
        "What should a cyclist do about a punctured tyre?",
        "Take the wheel off, locate the hole in the inner tube, patch it and inflate it again.",
        "The recommended tyre pressure is printed on the side of a bicycle tyre.",
    ),
    (
        "Can a library reader extend the loan without visiting the branch?",
        "Sign in to your online borrowing account and select Renew beside a book that has no holds.",
        "The library accepts book returns through a drop box beside the main entrance.",
    ),
    (
        "如何让刚煮好的米饭迅速降温再冷藏？",
        "把热饭分到几个浅盘中摊薄，散热后尽快放入冰箱。",
        "重新加热冷藏米饭时，可以加少量清水，盖好盖子蒸透。",
    ),
    (
        "火车票买错了日期，怎样换到另一天出发？",
        "打开铁路应用的订单，选中车票并点击改签，再选择新的乘车日期。",
        "到达目的地后，可以在铁路应用中申请开具电子发票。",
    ),
    (
        "给室内盆栽浇水之前，怎么确定土还湿不湿？",
        "用手指探入花盆表层下约两厘米，若泥土仍湿润就再等几天。",
        "给盆栽换土时，应选底部有排水孔的花盆。",
    ),
)


def _workload(suite, seed):
    if suite not in ("embedding", "reranker"):
        raise ValueError("Unknown retrieval suite")
    documents = [doc for _, answer, distractor in _CASES for doc in (answer, distractor)]
    random.Random(seed).shuffle(documents)
    queries = [q for q, _, _ in _CASES]
    targets = [documents.index(answer) for _, answer, _ in _CASES]
    return queries, documents, targets


def digest(suite, seed=42):
    workload = json.dumps([suite, *_workload(suite, seed)], ensure_ascii=False)
    return hashlib.sha256(workload.encode()).hexdigest()


def _normalize(vector):
    norm = math.hypot(*vector)
    if not norm or not math.isfinite(norm):
        raise RuntimeError("A nonzero finite embedding is required for cosine similarity")
    return [value / norm for value in vector]


def _call(result, size):
    elapsed = result["total_s"]
    if not elapsed > 0 or not math.isfinite(elapsed):
        raise RuntimeError("Invalid retrieval batch latency")
    return {
        "total_s": elapsed,
        "prompt_tokens": result.get("prompt_tokens"),
        "items": size,
        "items_s": size / elapsed,
    }


def _cosine_scores(client, queries, documents, targets, calls, batch_size):
    vectors = []
    batch = batch_size or len(queries)
    texts = [*queries, *documents]
    if client is None:
        # The demo sends nothing and assigns explicit basis vectors. Exercise
        # exactly the same normalization, scoring and ranking code as live runs.
        labels = [*targets, *range(len(documents))]
    for start in range(0, len(texts), batch):
        inputs = texts[start : start + batch]
        if client is None:
            rows = [
                [int(i == label) for i in range(len(documents))] for label in labels[start : start + batch]
            ]
            result = {"vectors": rows, "total_s": 0.012}
        else:
            result = client.embeddings(inputs)
        calls.append(_call(result, len(inputs)))
        vectors.extend(_normalize(vector) for vector in result["vectors"])
    dimensions = len(vectors[0])
    if any(len(vector) != dimensions for vector in vectors):
        raise RuntimeError("Embedding dimension changed between batches")
    scores = [
        [math.fsum(a * b for a, b in zip(q, d, strict=True)) for d in vectors[len(queries):]]
        for q in vectors[:len(queries)]
    ]
    return scores, dimensions


def evaluate(suite, client, *, seed=42, batch_size=None):
    """Grade a fixed workload. Transport or schema failures are benchmark errors."""
    queries, documents, targets = _workload(suite, seed)
    calls = []
    if suite == "embedding":
        scores, dimensions = _cosine_scores(client, queries, documents, targets, calls, batch_size)
    else:
        dimensions = None
        scores = []
        for query, target in zip(queries, targets, strict=True):
            if client is None:
                result = {"scores": [int(i == target) for i in range(len(documents))], "total_s": 0.024}
            else:
                result = client.rerank(query, documents)
            calls.append(_call(result, len(documents)))
            scores.append(result["scores"])

    # Use the worst tied position. A constant vector or all-equal relevance
    # scores cannot win credit based on document ordering.
    ranks = [
        sum(value >= row[target] for value in row) for row, target in zip(scores, targets, strict=True)
    ]
    hits = ranks.count(1)
    recall = hits / len(queries)
    mrr = math.fsum(1 / rank for rank in ranks) / len(queries)
    seconds = sum(call["total_s"] for call in calls)
    details = {
        "recall_at_1": recall,
        "mrr": mrr,
        "ranks": ranks,
        "queries": len(queries),
        "documents": len(documents),
        "batches": len(calls),
        "items_s": sum(call["items"] for call in calls) / seconds,
        "total_s": seconds,
    }
    if dimensions is not None:
        details["dimensions"] = dimensions
    # Preserve each workload-level score exactly once in the metric stream.
    calls[-1].update(recall_at_1=recall, mrr=mrr)
    passed = hits >= 5
    return {
        "passed": passed,
        "reason": f"Top-1 {hits}/{len(queries)} · MRR {mrr:.3f}",
        "calls": calls,
        "details": details,
        "status": "pass" if passed else "fail",
        "synthetic": client is None,
    }
