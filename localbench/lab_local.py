"""Supervised, single-request access to LocalBench's private local runners."""

from __future__ import annotations

import math
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import adapters, capacity, metrics


def preflight(config: dict, context: int, *, verified_context=0) -> tuple[dict, dict, dict]:
    """Allow safe first-tier foreground calibration, never automatic promotion."""
    base = capacity.baseline()
    policy = capacity.default_policy(base.get("physical"))
    if verified_context:
        policy["calibrated_context"] = verified_context
    verdict = capacity.preflight(config, context, base, policy)
    if verdict["level"] != "ok" and not verdict["calibration_allowed"]:
        reasons = list(verdict["reasons"])
        if context > 8192 and verdict["missing"]:
            reasons.append("实验模式缺少高档容量证据，请选择不超过 8192 token 的窗口")
        raise RuntimeError("本机容量预检未通过：" + "、".join(reasons))
    return base, policy, verdict


def _gguf_size(path):
    from .endpoints import _shards

    size = 0
    for shard in _shards(Path(path)):
        length = shard.stat().st_size
        if not length:
            raise ValueError("GGUF 缺少分片或文件为空")
        size += length
    return size


def _gguf_kv(metadata, concurrency):
    """Estimate dense, full-width K/V across slots. Runner layout is unverified."""
    arch = metadata.get("general.architecture")
    unknown = {"layout": "unknown", "verified": False}
    if arch not in ("llama", "qwen2", "qwen2moe", "qwen3", "qwen3moe", "mistral",
                    "gemma", "gemma2", "gemma3", "phi2", "phi3"):
        return unknown

    def value(field):
        item = metadata.get(f"{arch}.{field}")
        return item if type(item) is int and item > 0 else None

    layers = value("block_count")
    heads = value("attention.head_count")
    kv_heads = value("attention.head_count_kv") or heads
    embedding = value("embedding_length")
    if not (layers and heads and embedding) or embedding % heads:
        return unknown
    width = max(embedding // heads, value("attention.key_length") or 0,
                value("attention.value_length") or 0)
    return dict(layout="gqa", layers=layers, heads=kv_heads, head_dim=width,
                batch=concurrency, bytes=2, verified=False)


def gguf_preflight(path, context, *, concurrency=1, weights=None, metadata=None, verified_context=0):
    """Check all split weights and all slots before a managed GGUF launch."""
    if type(concurrency) is not int or concurrency < 1:
        raise ValueError("并发数必须是正整数")
    size = _gguf_size(path)
    if size <= 0 or (weights is not None and (type(weights) is not int or weights < size)):
        raise ValueError("GGUF 权重大小与本机文件不符")
    metadata = metadata or {}
    kv = _gguf_kv(metadata, concurrency)
    if concurrency > 1 and kv["layout"] == "unknown":
        raise RuntimeError("缺少可核对的 GGUF 缓存维度，请先使用单并发")
    maximum = metadata.get(f"{metadata.get('general.architecture')}.context_length")
    return preflight(dict(weights=weights or size, kv=kv, max_context=maximum), context,
                     verified_context=verified_context)


class Client:
    """One local model per foreground session, with no shared service or URL."""

    def __init__(self, backend, model, *, url=None, context=8192, concurrency=1, timeout=120):
        if backend not in ("mlx", "ollama") or url is not None:
            raise ValueError("受管客户端仅支持本机 MLX 目录和 Ollama 标签，不接受 URL")
        if type(concurrency) is not int or concurrency != 1:
            raise ValueError("受管 MLX 和 Ollama 仅支持单并发")
        if type(context) is not int or not 0 < context <= 2**24:
            raise ValueError("上下文必须为正整数")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 86400:
            raise ValueError("请求时限无效")
        if backend == "mlx":
            if not Path(model).is_absolute():
                raise ValueError("MLX 需要本机模型目录的绝对路径")
        else:
            adapters.check_tag(model)
        self.backend, self.model = backend, str(model)
        self.context, self.timeout, self.concurrency = context, timeout, concurrency
        self.identity = dict(backend=backend, model=Path(model).name if backend == "mlx" else model,
                             context=context, concurrency=1,
                             managed=True, foreground_only=True)
        self._worker = self._monitor = None
        self.verified_context = 0
        self.expected_digest = None
        self.sampling = {}
        self.on_text = None
        self._started = False
        self._busy = threading.Lock()
        self._state = threading.Lock()
        self._error = self._warning = None
        self._memory = dict(samples=0, peak_delta=None, swap_growth=None)

    def __enter__(self):
        if self._started:
            raise RuntimeError("受管会话不可复用")
        self._started = True
        self._check()
        config = adapters.inspect_model(self.model)
        if config.get("backend") != self.backend or config.get("managed") is not True:
            raise ValueError("模型入口与本机受管后端不符")
        if self.expected_digest is not None and config.get("digest") != self.expected_digest:
            raise RuntimeError("模型指纹已变化，请重新开始容量测试")
        self._base, policy, verdict = preflight(config, self.context, verified_context=self.verified_context)
        self._check()
        fields = ("format", "digest", "manifest_digest", "version", "engine", "mlx_version",
                  "weights", "quantization", "quantization_family", "bits", "group_size",
                  "revision", "template", "tokenizer", "cache_policy", "max_context", "architecture")
        self.identity.update({key: config.get(key) for key in fields})
        quantization = config.get("quantization")
        if self.backend == "ollama" and isinstance(quantization, str) and self.identity["bits"] is None:
            match = re.fullmatch(r"I?Q([1-8])(?:_[A-Z0-9_]+)?", quantization.upper())
            if match:
                self.identity.update(bits=int(match[1]), bits_source="quantization_level")
        experts, active = config.get("experts"), config.get("experts_per_token")
        if type(experts) is int and type(active) is int and 0 < active <= experts:
            self.identity.update(experts=experts, experts_per_token=active, expert_source="config.json")
        self.identity.update(policy=policy, preflight=verdict, memory=self._memory)
        try:
            # The managed process guard holds the ownership token. Never
            # include a PID, its token, or a worker environment in lab output.
            self._worker = adapters.open_backend(config, lambda _: None)
            self._monitor = capacity.Monitor(policy, self._base, self._pressure, self._sample)
            self._monitor.start()
            with self._operation():
                self.identity["startup"] = self._worker.start()
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *exc):
        self.close()

    def _sample(self, row):
        self._memory["samples"] += 1
        for field, key, sign in (("available", "peak_delta", -1), ("swap", "swap_growth", 1)):
            if row.get(field) is not None and self._base.get(field) is not None:
                delta = (row[field] - self._base[field]) * sign
                self._memory[key] = max(self._memory[key] or 0, delta)

    def _pressure(self, level, reason):
        self._memory["pressure_stop"] = level
        if level == "warning":
            self._warning = reason
        else:
            self._stop(RuntimeError, reason)

    def _stop(self, kind, reason):
        with self._state:
            if self._error is not None:
                return
            self._error = (kind, reason)
            worker = self._worker
        if worker is not None:
            worker.cancel()

    def _check(self):
        if self._error:
            kind, reason = self._error
            raise kind(reason)
        if self._warning:
            raise RuntimeError(self._warning)

    def cancel(self):
        self._stop(InterruptedError, "本机实验已取消")

    def close(self):
        if self._worker is None:
            return
        try:
            if not self._worker.close():
                raise RuntimeError("无法确认本机受管进程已释放，请停止后续实验")
        finally:
            if self._monitor is not None:
                self._monitor.stop()
            self._worker = self._monitor = None

    @contextmanager
    def _operation(self):
        if not self._busy.acquire(blocking=False):
            raise RuntimeError("本机受管会话同一时间只能处理一个请求")
        try:
            self._check()
            if self._worker is None:
                raise RuntimeError("请先进入受管会话")
            # Socket inactivity timeouts alone cannot bound a stalled trickle.
            timer = threading.Timer(self.timeout, self._stop, args=(TimeoutError, "本机请求超时"))
            timer.daemon = True
            timer.start()
            try:
                yield
            except NotImplementedError:
                raise
            except Exception:
                if self._error:
                    self._check()
                self.cancel()  # Never read a stale reply on the following request.
                raise
            finally:
                timer.cancel()
                timer.join()
            if self._error:
                self._check()
        finally:
            self._busy.release()

    def count(self, text):
        if not isinstance(text, str):
            raise ValueError("分词仅支持文本")
        with self._operation():
            if self.backend == "mlx" and self.sampling.get("think"):
                return self._worker.count(text, think=True)
            return self._worker.count(text)

    def chat(self, messages, *, max_tokens=128, seed=42, tools=None):
        if tools:
            raise NotImplementedError("受管 MLX 和 Ollama 实验暂不支持工具调用")
        if (not isinstance(messages, (list, tuple)) or len(messages) != 1
                or not isinstance(messages[0], dict) or messages[0].get("role") != "user"
                or not isinstance(messages[0].get("content"), str) or messages[0].get("images")):
            raise NotImplementedError("受管 MLX 和 Ollama 实验只接受一条纯文本用户消息")
        if type(max_tokens) is not int or not 0 < max_tokens < self.context or type(seed) is not int:
            raise ValueError("输出长度或随机种子无效")
        options = dict(context=self.context, seed=seed, timeout=self.timeout, max_tokens=max_tokens,
                       temperature=0.0, top_k=0, top_p=1.0, prefill_step_size=2048, think=False)
        options.update(self.sampling)
        from .lab_evidence import stream_gaps
        first = boundary = end = counters = None
        parts, arrivals = [], []
        with self._operation():
            start = time.monotonic_ns()
            for event in self._worker.generate(messages[0]["content"], options):
                now = time.monotonic_ns()
                if boundary is None and event["type"] in ("text", "thinking"):
                    boundary = now
                if event["type"] == "text":
                    text = event["text"]
                    if text.strip():
                        arrivals.append((now - start) / 1e9)
                        if first is None:
                            first = now
                    parts.append(text)
                    if self.on_text:
                        self.on_text(text)
                elif event["type"] == "stream_end":
                    end = now
                elif event["type"] == "done":
                    counters = event
                    if end is None:
                        end = now
                    break
            if counters is None:
                raise ConnectionError("本机模型流缺少完成事件")
        if counters.get("text_separable") is False:
            first = None
        if counters.get("engine"):
            self.identity["engine"] = counters["engine"]
        measured = metrics.measure(dict(start_ns=start, first_ns=first, end_ns=end,
                                        normal=True, counters=counters))
        return dict(
            **(stream_gaps(arrivals) if first is not None else {}),
            _start=start / 1e9, _boundary=boundary / 1e9 if boundary else None, _end=end / 1e9,
            text="".join(parts), tool_calls=[], streamed=True, finish_reason=counters.get("done_reason"),
            prompt_tokens=counters.get("prompt_eval_count"), completion_tokens=counters.get("eval_count"),
            reasoning_tokens=counters.get("thinking_tokens"), cache_hits=counters.get("cache_hits"),
            ttft_s=measured["ttft_s"], total_s=measured["total_s"],
            generation_source="native" if measured["generation_tps"] is not None else None,
            generation_tps=measured["generation_tps"], input_tps=measured["input_tps"],
            prompt_tps=measured["prompt_tps"], peak_memory=counters.get("peak_memory"),
            context=counters.get("context"), truncated=counters.get("truncated"),
        )
