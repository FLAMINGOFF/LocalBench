"""Deterministic replay fixtures. The simulator never opens a model or socket."""
from __future__ import annotations

from hashlib import sha256

GIB = 1 << 30
NANO = 1_000_000_000
NAMES = ("demo:a", "demo:b")
FAULTS = ("truncate", "cache", "ceiling", "critical", "leak", "disconnect",
          "timeout", "short-soak", "over-budget")


def machine():
    return dict(chip="合成设备 · 512 GB", os="simulator", physical=512 * GIB,
                available=470 * GIB, disk_free=800 * GIB, metal=384 * GIB,
                wired_limit=384 * GIB, wired=5 * GIB, compressed=0, cached=0,
                swap=0, pressure="normal", stable=True, sample_count=25, duration_s=5)


def config(name, fault=None):
    if name not in NAMES:
        raise ValueError("未知模拟配置")
    bits = 4 if name == NAMES[0] else 8
    weights = round(465.7 * GIB) if fault == "over-budget" else bits * 22 * GIB
    return dict(
        name=name, backend="demo", engine="simulator", version="2",
        digest=sha256(name.encode()).hexdigest(), template="demo-chat-v1",
        tokenizer="demo-character-v1", quantization=dict(bits=bits, mode="affine", group_size=64),
        bits=bits, group_size=64, quantization_family="affine", format="synthetic",
        source_digest=sha256(b"demo").hexdigest(), revision="synthetic-v1", cache_policy="empty", managed=True, weights=weights, gpu=weights + 25 * GIB,
        kv=dict(layout="gqa", layers=32, heads=8, head_dim=128, bytes=2, verified=True),
        workspace_prefill=8 * GIB, workspace_decode=4 * GIB, overhead=GIB,
        read_buffer=2 * GIB, conversion=0, wired_required=False, wired=0,
        max_context=128000 if fault == "ceiling" else 131072,
    )


class Clock:
    """Virtual monotonic clock. Wall time is fixed once per session."""

    def __init__(self, epoch=0.0):
        self.epoch = epoch
        self.ns = 0

    def monotonic_ns(self):
        return self.ns

    def time(self):
        return self.epoch + self.ns / NANO

    def sleep(self, seconds):
        self.ns += round(seconds * NANO)


def response(name, attempt, question, fault, advance):
    """Independent time offsets and native counters, as in design §08."""
    a = name == NAMES[0]
    phase = attempt["phase"]
    case = attempt["case"]
    index = int(case.split("-")[-1]) if "-" in case else 1
    answer = question["expected"] or "示例正文"
    seconds = 2.8 if a else 3.6
    wait = .8 if a else 1.21
    if phase == "short":
        seconds += (index - 3) * .08
        wait += (index - 3) * .02
    if phase in ("retrieval", "soak", "document"):
        seconds = (40 if a else 60) * attempt["context"] / 32768
        wait = seconds - 1
    if phase == "zh" and index in ((4, 16) if a else (4,)):
        answer = "?"
    if phase == "soak" and a and index == 7:
        answer = "?"
    if phase == "python":
        answer = "pass" if index <= (8 if a else 9) else "fail"
    advance(.1)
    yield dict(type="thinking", text="…")
    if phase == "short" and index == 2:
        if fault == "timeout":
            raise TimeoutError
        if fault == "disconnect":
            return
    advance(wait - .1)
    yield dict(type="text", text=answer)
    advance(seconds - wait)
    count = question.get("input_tokens") or len(question["prompt"])
    truncated = phase == "retrieval" and fault == "truncate"
    hits = 0
    if fault == "cache" and phase == "short":
        hits = [0, min(5, count), None, 0, None][index - 1]
    yield dict(type="done", prompt_eval_count=count - int(truncated), cache_hits=hits,
               prompt_eval_duration=max(1, round(wait * NANO)), eval_count=80,
               eval_duration=(2 if a else 3) * NANO, done_reason="stop",
               engine="simulator", think=False, context=attempt["context"], truncated=truncated)
