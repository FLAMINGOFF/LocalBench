"""Local OpenAI-compatible endpoints and isolated, on-demand GGUF workers."""

from __future__ import annotations

import base64
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_URLS = {
    backend: f"http://127.0.0.1:{port}/v1"
    for backend, port in (
        ("lmstudio", 1234),
        ("llama.cpp", 8080),
        ("omlx", 8000),
        ("openai", 8000),
        ("ollama-api", 11434),
    )
}
KV_TYPES = ("f16", "q8_0", "q4_0")
_MAX_BYTES = 16 * 1024 * 1024
_SPLIT = re.compile(r"(.+)-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
# general.file_type is the model-level enum from llama.h, not a tensor type.
_TYPES = [
    "F32",
    "F16",
    "Q4_0",
    "Q4_1",
    "-",
    "-",
    "-",
    "Q8_0",
    "Q5_0",
    "Q5_1",
    "Q2_K",
    "Q3_K_S",
    "Q3_K_M",
    "Q3_K_L",
    "Q4_K_S",
    "Q4_K_M",
    "Q5_K_S",
    "Q5_K_M",
    "Q6_K",
    "IQ2_XXS",
    "IQ2_XS",
    "Q2_K_S",
    "IQ3_XS",
    "IQ3_XXS",
    "IQ1_S",
    "IQ4_NL",
    "IQ3_S",
    "IQ3_M",
    "IQ2_S",
    "IQ2_M",
    "IQ4_XS",
    "IQ1_M",
    "BF16",
    "-",
    "-",
    "-",
    "TQ1_0",
    "TQ2_0",
    "MXFP4_MOE",
    "NVFP4",
    "Q1_0",
    "Q2_0",
    "F8_E4M3",
]


class _HTTPError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Local endpoint returned HTTP {status}")


def _address(backend, url):
    if backend not in DEFAULT_URLS:
        raise ValueError("Unsupported local backend")
    try:
        value = url if url is not None else DEFAULT_URLS[backend]
        if not isinstance(value, str) or re.search(r"[\s?#@%\\]", value):
            raise ValueError
        parsed = urlsplit(value)
        host = "127.0.0.1" if parsed.hostname == "localhost" else parsed.hostname
        ip = ipaddress.ip_address(host)
        if not ip.is_loopback or parsed.scheme not in ("http", "https") or parsed.port == 0:
            raise ValueError
        path = parsed.path.rstrip("/") or "/v1"
        if not re.fullmatch(r"(/[A-Za-z0-9_-]+)+", path):
            raise ValueError
        return parsed.scheme, str(ip), parsed.port or (443 if parsed.scheme == "https" else 80), path
    except (ValueError, TypeError, UnicodeError):
        raise ValueError("Use a loopback HTTP(S) API base URL without credentials or query") from None


def _check_messages(messages):
    if not isinstance(messages, (list, tuple)) or not messages:
        raise ValueError("Expected a nonempty conversation")
    for message in messages:
        if not isinstance(message, dict):
            raise TypeError("Invalid message")
        if any(key in message for key in ("images", "image_url", "audio", "file")):
            raise ValueError("Use inline image_url parts for media")
        content = message.get("content")
        if content is None or isinstance(content, str):
            continue
        if not isinstance(content, list):
            raise TypeError("Invalid message content")
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                continue
            if isinstance(part, dict) and part.get("type") == "input_audio":
                audio = part.get("input_audio")
                raw = audio.get("data") if isinstance(audio, dict) else None
                if (not isinstance(raw, str) or not raw or len(raw) > (_MAX_BYTES + 2) // 3 * 4
                        or audio.get("format") not in ("mp3", "wav")
                        or len(base64.b64decode(raw, validate=True)) > _MAX_BYTES):
                    raise ValueError("Invalid inline audio")
                continue
            image = part.get("image_url") if isinstance(part, dict) else None
            data = image.get("url") if isinstance(image, dict) else None
            if not (
                isinstance(data, str)
                and part.get("type") == "image_url"
                and re.match(r"data:image/(?:png|jpeg|webp);base64,", data)
            ):
                raise ValueError("Only inline PNG, JPEG or WebP images are accepted")
            encoded = data.split(",", 1)[1]
            if (
                not encoded
                or len(encoded) > (_MAX_BYTES + 2) // 3 * 4
                or len(base64.b64decode(encoded, validate=True)) > _MAX_BYTES
            ):
                raise ValueError("Invalid image size")


def _shutdown(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _nonnegative(value):
    if type(value) is int and value >= 0:
        return value


def _finite(value):
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _check_texts(texts):
    if not (isinstance(texts, list) and texts and all(isinstance(t, str) and t.strip() for t in texts)):
        raise ValueError("Expected a batch of nonempty texts")


def _ordered(rows, size, *, positional=False):
    if not isinstance(rows, list) or len(rows) != size or not all(isinstance(r, dict) for r in rows):
        raise RuntimeError("Incomplete retrieval batch")
    if positional and all("index" not in row for row in rows):
        return rows
    ordered = [None] * size
    for row in rows:
        index = _nonnegative(row.get("index"))
        if index is None or index >= size or ordered[index] is not None:
            raise RuntimeError("Invalid retrieval batch indices")
        ordered[index] = row
    return ordered


def _events(response):
    """Yield complete SSE messages, or a single JSON response from a non-streaming server."""
    remaining = _MAX_BYTES
    data = []
    sse = "text/event-stream" in (response.getheader("Content-Type") or "").lower()
    while True:
        line = response.readline(remaining + 1)
        remaining -= len(line)
        if remaining < 0:
            raise RuntimeError("Endpoint response exceeds limit")
        if not line and not data:
            return
        line = line.strip()
        if not sse and line.startswith(b"{"):
            raw = response.read(remaining + 1)
            if len(raw) > remaining:
                raise RuntimeError("Endpoint response exceeds limit")
            yield False, json.loads(line + raw)
            return
        if line.startswith(b"data:"):
            sse = True
            data.append(line[5:].strip())
        elif not line and data:
            value = b"\n".join(data)
            data.clear()
            if value == b"[DONE]":
                yield True, None
                return
            yield True, json.loads(value)


def _chat_result(response, start, on_text=None):
    from .lab_evidence import stream_gaps
    text, calls, arrivals = [], {}, []
    first = last = finish = usage = speed = prompt_speed = truncated = None
    drafted = accepted = None
    reasoning = False
    boundary = None
    streamed = completed = received = False
    for streamed, event in _events(response):
        if event is None:
            completed = True
            break
        if not isinstance(event, dict) or "error" in event:
            raise RuntimeError("Local endpoint reported an inference error")
        usage = event.get("usage") or usage
        if type(event.get("truncated")) is bool:
            truncated = event["truncated"]
        timing = event.get("timings") or {}
        if "draft_n" in timing:
            drafted = _nonnegative(timing["draft_n"])
            accepted = _nonnegative(timing.get("draft_n_accepted"))
            if drafted is None or (accepted is not None and accepted > drafted):
                drafted = accepted = None
        rate = timing.get("predicted_per_second")
        if type(rate) in (int, float) and rate > 0 and math.isfinite(rate):
            speed = rate
        prefill = timing.get("prompt_per_second")
        if type(prefill) in (int, float) and prefill > 0 and math.isfinite(prefill):
            prompt_speed = prefill
        if not event.get("choices"):
            continue
        choice = event["choices"][0]
        received = True
        finish = choice.get("finish_reason") or finish
        delta = choice.get("delta") or choice.get("message") or {}
        if any(delta.get(key) for key in ("reasoning_content", "reasoning", "thinking")):
            reasoning = True
        content = delta.get("content")
        if streamed and boundary is None and (content or reasoning):
            boundary = time.monotonic()
        if isinstance(content, str) and content:
            text.append(content)
            if streamed and content.strip():
                last = time.monotonic() - start
                arrivals.append(last)
                if first is None:
                    first = last
            if on_text:
                on_text(content)
        for pos, item in enumerate(delta.get("tool_calls") or []):
            idx = item.get("index", pos)
            if type(idx) is not int or not 0 <= idx < 1024:
                raise RuntimeError("Invalid tool index")
            call = calls.setdefault(idx, {"type": "function", "function": {"name": "", "arguments": ""}})
            if item.get("id"):
                call["id"] = item["id"]
            fn = item.get("function") or {}
            call["function"]["name"] += fn.get("name") or ""
            arg = fn.get("arguments", "")
            call["function"]["arguments"] += arg if isinstance(arg, str) else json.dumps(arg)
    total = time.monotonic() - start
    if not received or (streamed and not (completed or finish)):
        raise ConnectionError("Incomplete chat response")
    usage = usage or {}
    details = usage.get("completion_tokens_details") or {}
    prompt_info = usage.get("prompt_tokens_details") or {}
    body = "".join(text)
    if "<think>" in body or "<|channel|>" in body:
        first = None
    tokens = _nonnegative(usage.get("completion_tokens"))
    source = "server" if speed is not None else None
    if (
        not source
        and first is not None
        and last > first
        and tokens
        and tokens > 1
        and not (reasoning or calls or details.get("reasoning_tokens"))
    ):
        # An approximation from reported token count and *visible* stream
        # boundaries. A chunk can contain many tokens or a partial token.
        speed = (tokens - 1) / (last - first)
        source = "estimated"
    return {
        **(stream_gaps(arrivals) if first is not None else {}),
        "_start": start,
        "_boundary": boundary,
        "_end": start + total,
        "text": body,
        "tool_calls": [calls[i] for i in sorted(calls)],
        "prompt_tokens": _nonnegative(usage.get("prompt_tokens")),
        "completion_tokens": tokens,
        "generation_source": source,
        "input_tps": prompt_speed,
        "prompt_tps": None,
        "peak_memory": None,
        "truncated": truncated,
        "reasoning_tokens": _nonnegative(details.get("reasoning_tokens")),
        "cache_hits": _nonnegative(prompt_info.get("cached_tokens")),
        "draft_tokens": drafted,
        "accepted_tokens": accepted,
        "draft_acceptance": accepted / drafted if drafted and accepted is not None else None,
        "ttft_s": first,
        "total_s": total,
        "generation_tps": speed,
        "streamed": streamed,
        "finish_reason": finish,
    }


class Client:
    """Use one client per benchmark. Each request owns its own TCP connection."""

    def __init__(
        self,
        backend,
        model,
        *,
        url=None,
        context=8192,
        concurrency=1,
        timeout=120,
        kv_type=None,
        draft=None,
        anonymous=False,
    ):
        if type(context) is not int or not 1 <= context <= 2**24:
            raise ValueError("Invalid context")
        if type(concurrency) is not int or not 1 <= concurrency <= 256:
            raise ValueError("Invalid concurrency")
        if type(timeout) not in (int, float) or not 0 < timeout <= 86400:
            raise ValueError("Invalid timeout")
        if not isinstance(model, str) or not model.strip() or any(ord(c) < 32 for c in model):
            raise ValueError("Invalid model name")
        if backend == "ollama-api" and re.search(r"(^|[-:/])cloud($|[-:/])", model, re.IGNORECASE):
            raise ValueError("Ollama cloud tags are not local models")
        self.backend, self.model = backend, model
        self.context, self.concurrency, self.timeout = context, concurrency, timeout
        self._proc = self._monitor = self._home = None
        self._diagnostics = None
        self._cancelled = threading.Event()
        self._warning = threading.Event()
        self._lock = threading.Lock()
        self._sockets = set()
        self._counts = {}
        self._actual_context = None
        self.sampling = {}
        self.offload = None
        self.prefix_cache = False
        self.verified_context = 0
        self.expected_digest = None
        self.on_text = None
        managed = backend == "gguf"
        if not managed and (kv_type is not None or draft is not None):
            raise ValueError("KV precision and draft models require managed GGUF")
        if kv_type is not None and kv_type not in KV_TYPES:
            raise ValueError("Unsupported GGUF KV cache type")
        self._kv_type = kv_type
        self._draft = _shards(Path(draft)) if draft is not None else []
        if managed:
            if url is not None:
                raise ValueError("Managed GGUF does not accept an endpoint URL")
            self._paths = _shards(Path(model))
            self._key = secrets.token_hex(32)
            self._alias = "localbench-" + secrets.token_hex(12)
        else:
            self._address = _address(backend, url)
            self._key = "" if anonymous else os.getenv("LOCALBENCH_API_KEY", "")
            if self._key and not re.fullmatch(r"[!-~]{1,8192}", self._key):
                raise ValueError("Invalid LOCALBENCH_API_KEY")
            self._alias = model
        self.identity = {
            "backend": backend,
            "model": Path(model).name if managed else model,
            "context": context,
            "concurrency": concurrency,
            "managed": managed,
            "format": "GGUF" if managed else None,
            "digest": None,
            "weights": None,
            "quantization": None,
            "bits": None,
        }

    def __enter__(self):
        if self.backend == "gguf":
            try:
                self._start()
            except BaseException:
                self.close()
                raise
        return self

    def __exit__(self, *args):
        self.close()

    def cancel(self):
        self._cancelled.set()
        with self._lock:
            sockets = tuple(self._sockets)
        for sock in sockets:
            _shutdown(sock)
        process = self._proc
        if process:
            process.stdin.close()

    def close(self):
        self.cancel()
        status = 0
        if self._monitor:
            self._monitor.stop()
            self._monitor = None
        if self._proc:
            try:
                status = self._proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                raise RuntimeError("Could not verify llama-server shutdown") from None
            if self._diagnostics:
                self._diagnostics.join(timeout=1)
            self._proc = None
        if self._home:
            self._home.cleanup()
            self._home = None
        if status:
            raise RuntimeError("Managed llama-server exited unexpectedly")

    def _check(self):
        if self._cancelled.is_set():
            raise InterruptedError("Local request cancelled")
        if self._warning.is_set():
            raise RuntimeError("Memory pressure paused GGUF dispatch")
        if self.backend == "gguf" and (not self._proc or self._proc.poll() is not None):
            raise RuntimeError("Managed llama-server is not running")

    @contextmanager
    def _request(self, path, payload=None, *, deadline=None):
        self._check()
        deadline = deadline or time.monotonic() + self.timeout
        scheme, host, port, _ = self._address
        transport = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        conn = transport(host, port, timeout=max(0.001, deadline - time.monotonic()))
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._key:
            headers["Authorization"] = "Bearer " + self._key
        body = (
            None if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        )
        if body and len(body) > 64 * 1024**2:
            raise ValueError("Request exceeds limit")
        sock = timer = None
        try:
            conn.connect()
            sock = conn.sock
            with self._lock:
                self._sockets.add(sock)
            self._check()
            # Socket timeouts alone reset on each read. Keep a wall-clock limit
            # for servers that emit heartbeats forever without completing.
            timer = threading.Timer(max(0, deadline - time.monotonic()), _shutdown, args=(sock,))
            timer.daemon = True
            timer.start()
            conn.request("GET" if body is None else "POST", path, body=body, headers=headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise _HTTPError(response.status)
                yield response
        except (_HTTPError, InterruptedError):
            raise
        except (OSError, http.client.HTTPException, ValueError, AttributeError, TypeError, KeyError):
            if self._cancelled.is_set():
                raise InterruptedError("Local request cancelled") from None
            if time.monotonic() >= deadline:
                raise TimeoutError("Local endpoint timed out") from None
            raise ConnectionError("Local endpoint unavailable or invalid response") from None
        finally:
            if timer:
                timer.cancel()
            if sock:
                with self._lock:
                    self._sockets.discard(sock)
            conn.close()
        self._check()
        if time.monotonic() >= deadline:
            raise TimeoutError("Local endpoint timed out")

    def _json(self, path, payload=None, *, deadline=None):
        with self._request(path, payload, deadline=deadline) as response:
            data = response.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                raise RuntimeError("Endpoint response exceeds limit")
            result = json.loads(data)
            if not isinstance(result, dict) or "error" in result:
                raise RuntimeError("Invalid local endpoint response")
            return result

    def _models(self, deadline=None):
        data = self._json(self._address[3] + "/models", deadline=deadline).get("data")
        if not isinstance(data, list):
            raise TypeError("Endpoint returned an invalid model list")
        ids = [
            m["id"]
            for m in data
            if isinstance(m, dict)
            and isinstance(m.get("id"), str)
            and not m.get("remote_host")
            and not m.get("remote_model")
        ]
        if self.backend == "ollama-api":
            ids = [name for name in ids if not re.search(r"(^|[-:/])cloud($|[-:/])", name, re.IGNORECASE)]
        return sorted(set(ids))

    def _batch(self, path, payload, *, fallback=None):
        if self.backend == "gguf":
            raise ValueError("Use a local embedding or reranking API for retrieval")
        started = time.monotonic()
        deadline = started + self.timeout
        body = dict(payload, model=self._alias)
        try:
            response = self._json(self._address[3] + path, body, deadline=deadline)
        except _HTTPError as error:
            if error.status not in (404, 405) or not fallback:
                raise
            response = self._json(fallback, body, deadline=deadline)
        elapsed = time.monotonic() - started
        usage = response.get("usage")
        tokens = _nonnegative(usage.get("prompt_tokens")) if isinstance(usage, dict) else None
        return response, {"total_s": elapsed, "prompt_tokens": tokens}

    def embeddings(self, inputs):
        """Return one vector per text, in original input order."""
        _check_texts(inputs)
        data, call = self._batch("/embeddings", {"input": inputs})
        rows = _ordered(data.get("data"), len(inputs), positional=True)
        vectors = [row.get("embedding") for row in rows]
        for vector in vectors:
            if (
                not isinstance(vector, list)
                or not 1 <= len(vector) <= 65536
                or len(vector) != len(vectors[0])
                or not all(_finite(x) for x in vector)
            ):
                raise RuntimeError("Invalid embedding vector")
        return dict(call, vectors=vectors)

    def rerank(self, query, documents):
        """Score every document. A sorted subset cannot establish complete ranks."""
        _check_texts([query])
        _check_texts(documents)
        base = self._address[3]
        fallback = base.removesuffix("/v1") + "/rerank" if base.endswith("/v1") else None
        data, call = self._batch(
            "/rerank",
            {"query": query, "documents": documents, "top_n": len(documents)},
            fallback=fallback,
        )
        rows = _ordered(data.get("results", data.get("data")), len(documents))
        scores = [row.get("relevance_score", row.get("score")) for row in rows]
        if not all(_finite(score) for score in scores):
            raise RuntimeError("Invalid document relevance score")
        return dict(call, scores=scores)

    def chat(self, messages, *, max_tokens=128, seed=42, tools=None):
        _check_messages(messages)
        if type(max_tokens) is not int or not 0 < max_tokens < self.context or type(seed) is not int:
            raise ValueError("Invalid output token limit")
        body = {
            "model": self._alias,
            "messages": messages,
            "temperature": self.sampling.get("temperature", 0),
            "max_tokens": max_tokens,
            "seed": seed,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.prefix_cache and self.backend in ("gguf", "llama.cpp"):
            body["cache_prompt"] = True
        if self.sampling.get("top_p", 1) != 1:
            body["top_p"] = self.sampling["top_p"]
        if self.sampling.get("top_k", 0):
            body["top_k"] = self.sampling["top_k"]
        if self.backend in ("gguf", "llama.cpp") and self.sampling:
            body["chat_template_kwargs"] = {"enable_thinking": self.sampling.get("think", False)}
        elif self.sampling.get("think"):
            body["reasoning_effort"] = "high"
        if tools:
            if not all(isinstance(t, dict) and t.get("type") == "function" for t in tools):
                raise ValueError("Only function tools are accepted")
            body["tools"] = tools
        path = self._address[3] + "/chat/completions"
        start = time.monotonic()
        deadline = start + self.timeout
        try:
            with self._request(path, body, deadline=deadline) as response:
                result = _chat_result(response, start, self.on_text)
        except _HTTPError as exc:
            if exc.status not in (400, 422, 501):
                raise
            # Never replay a partially received answer.
            body.pop("stream_options")
            body["stream"] = False
            with self._request(path, body, deadline=deadline) as response:
                result = _chat_result(response, start, self.on_text)
        result["context"] = self._actual_context
        if self._draft and result["draft_tokens"]:
            self.identity.update(draft_active=True, draft_source="timings.draft_n")
        # llama-server does not expose a truncation flag in every OpenAI
        # completion. Require a matching single-user template count and enough
        # measured slot capacity before recording full input evidence.
        if (
            self.backend == "gguf"
            and not tools
            and len(messages) == 1
            and messages[0].get("role") == "user"
            and isinstance(messages[0].get("content"), str)
            and result["truncated"] is None
            and self._actual_context
        ):
            key = hashlib.sha256(messages[0]["content"].encode()).digest()
            with self._lock:
                expected = self._counts.get(key)
            actual = result["prompt_tokens"]
            if (
                expected
                and actual is not None
                and expected + max_tokens <= self._actual_context
                and expected >= actual
            ):
                result["truncated"] = expected > actual
        return result

    def count(self, text):
        if self.backend not in ("gguf", "llama.cpp"):
            raise NotImplementedError("Template-aware token counts are unavailable")
        root = self._address[3].removesuffix("/v1")
        deadline = time.monotonic() + self.timeout
        try:
            payload = {"messages": [{"role": "user", "content": text}], "model": self._alias}
            if self.sampling:
                payload["chat_template_kwargs"] = {"enable_thinking": self.sampling.get("think", False)}
            rendered = self._json(
                root + "/apply-template",
                payload,
                deadline=deadline,
            )
            if not isinstance(rendered.get("prompt"), str):
                raise NotImplementedError("Missing chat template evidence")
            data = self._json(
                root + "/tokenize",
                {"content": rendered["prompt"], "add_special": True, "parse_special": True},
                deadline=deadline,
            )
        except _HTTPError as exc:
            if exc.status not in (400, 404, 405, 422, 501):
                raise
            raise NotImplementedError("Template-aware token counts are unavailable") from None
        tokens = data.get("tokens")
        if not isinstance(tokens, list) or not tokens or not all(type(t) is int for t in tokens):
            raise NotImplementedError("Missing tokenizer evidence")
        if self.backend == "gguf":
            with self._lock:
                if len(self._counts) >= 64:
                    self._counts.pop(next(iter(self._counts)))
                self._counts[hashlib.sha256(text.encode()).digest()] = len(tokens)
        return len(tokens)

    def observe_kv(self, prompt_tokens):
        """Measure the retained logical token count of our exclusive, idle GGUF slot."""
        if self.backend != "gguf" or self.concurrency != 1:
            return {}
        try:
            with self._request("/slots", deadline=time.monotonic() + min(1, self.timeout)) as response:
                raw = response.read(65537)
                if len(raw) > 65536:
                    return {}
                slots = json.loads(raw)
            if not isinstance(slots, list) or len(slots) != 1 or not isinstance(slots[0], dict):
                return {}
            slot = slots[0]
            used = _nonnegative(slot.get("n_prompt_tokens"))
            capacity = _nonnegative(slot.get("n_ctx"))
            if slot.get("is_processing") is not False or not capacity or used is None or used > capacity:
                return {}
            result = {"kv_tokens": used, "kv_occupancy_pct": used * 100 / capacity}
            if _nonnegative(prompt_tokens) is not None and used >= prompt_tokens:
                result["kv_growth_tokens"] = used - prompt_tokens
            return result
        except (ConnectionError, RuntimeError, TimeoutError):
            return {}

    def loaded_models(self):
        """Only a live model listing can provide evidence of residency."""
        if self.backend != "ollama-api":
            return None
        result = self._json(self._address[3].removesuffix("/v1") + "/api/ps")
        return {m.get("name") for m in result.get("models", []) if isinstance(m, dict)
                and isinstance(m.get("name"), str) and not m.get("remote_host")}

    def _start(self):
        from . import capacity
        from .lab_local import gguf_preflight

        if self._proc or self._cancelled.is_set():
            raise RuntimeError("Managed clients cannot be reused")
        executable = _llama_server()
        with open(executable, "rb") as binary:
            self.identity["binary_digest"] = hashlib.file_digest(binary, "sha256").hexdigest()

        def snapshot():
            return [
                (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
                for s in (path.stat() for path in [*self._paths, *self._draft])
            ]

        locked = snapshot()
        metadata, weights, digest = _inspect(self._paths, self._cancelled)
        if self.expected_digest is not None and digest != self.expected_digest:
            raise RuntimeError("GGUF fingerprint changed during capacity calibration")
        ftype = metadata.get("general.file_type")
        quant = _TYPES[ftype] if type(ftype) is int and 0 <= ftype < len(_TYPES) else "-"
        bits = re.search(r"\d+", quant)
        experiment = bool(self._kv_type or self._draft)
        if experiment:
            self.identity.update(kv_type=self._kv_type, kv_active=None, kv_source=None)
            models = [(metadata, weights)]
            if self._draft:
                info, size, fingerprint = _inspect(self._draft, self._cancelled)
                models.append((info, size))
                self.identity.update(
                    draft=self._draft[0].name,
                    draft_digest=fingerprint,
                    draft_weights=size,
                    draft_active=None,
                    draft_source=None,
                )
            estimates, (base, policy, verdict) = _experiment_preflight(
                models, self.context, self.concurrency, self._kv_type, self.verified_context
            )
            self.identity.update(estimates)
        else:
            base, policy, verdict = gguf_preflight(
                self._paths[0],
                self.context,
                weights=weights,
                concurrency=self.concurrency,
                metadata=metadata,
                verified_context=self.verified_context,
            )
        memory = {"samples": 0, "peak_delta": None, "swap_growth": None}
        arch = metadata.get("general.architecture")
        experts = _nonnegative(metadata.get(f"{arch}.expert_count"))
        active = _nonnegative(metadata.get(f"{arch}.expert_used_count"))
        if experts and active and active <= experts:
            self.identity.update(experts=experts, experts_per_token=active, expert_source="gguf.metadata")
        self.identity.update(
            engine="llama.cpp",
            digest=digest,
            weights=weights,
            shards=len(self._paths),
            architecture=arch,
            parameters=metadata.get("localbench.parameters"),
            max_context=metadata.get(f"{arch}.context_length"),
            quantization=None if quant == "-" else quant,
            bits=int(bits[0]) if bits else None,
            policy=policy,
            preflight=verdict,
            memory=memory,
        )

        def sample(row):
            memory["samples"] += 1
            for key, param, sign in (("available", "peak_delta", -1), ("swap", "swap_growth", 1)):
                if row.get(key) is not None and base.get(key) is not None:
                    memory[param] = max(memory[param] or 0, (row[key] - base[key]) * sign)

        def pressure(level, reason):
            memory.update(pressure_stop=level)
            if level == "warning":
                self._warning.set()
            else:
                self.cancel()

        self._home = tempfile.TemporaryDirectory(prefix="localbench-gguf-")
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        self._address = ("http", "127.0.0.1", port, "/v1")
        if self._cancelled.is_set():
            raise InterruptedError("Local request cancelled")
        if snapshot() != locked:
            raise RuntimeError("GGUF changed during preflight")
        # The pipe supervisor outlives an abruptly terminated orchestrator. Its
        # only child is the exact server it started. No shared service is killed.
        command = [
            executable,
            "-m",
            str(self._paths[0]),
            "--alias",
            self._alias,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--offline",
            "--no-webui",
            "--ctx-size",
            str(self.context * self.concurrency),
            "--parallel",
            str(self.concurrency),
            "--jinja",
            "-ngl",
            {None: "auto", "cpu": "0", "gpu": "all"}[self.offload],
            "--no-context-shift",
            "--no-cache-prompt",
            "--cache-ram",
            "0",
        ]
        diagnostics = experiment or self.offload is not None
        if self.offload == "cpu":
            command.extend(["--device", "none"])
        if self.offload is not None:
            self.identity.update(offload=self.offload, offload_verified=False, offloaded_layers=None)
        if diagnostics:
            command.extend(["--verbosity", "4"])
        if self._kv_type:
            command.extend(
                [
                    "--cache-type-k",
                    self._kv_type,
                    "--cache-type-v",
                    self._kv_type,
                    "--flash-attn",
                    "on",
                ]
            )
        if self._draft:
            command.extend(["--spec-type", "draft-simple", "--spec-draft-model", str(self._draft[0])])
        self._proc = subprocess.Popen(
            [sys.executable, "-I", "-B", __file__, *command],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE if diagnostics else subprocess.DEVNULL,
            start_new_session=True,
            cwd=self._home.name,
            env={
                "PATH": os.environ.get("PATH", os.defpath),
                "HOME": self._home.name,
                "LLAMA_API_KEY": self._key,
                "LLAMA_ARG_OFFLINE": "1",
                "HF_HUB_OFFLINE": "1",
            },
        )
        if diagnostics:
            evidence, ready = {}, threading.Event()
            self._diagnostics = threading.Thread(
                target=_read_diagnostics, args=(self._proc.stderr, evidence, ready), daemon=True
            )
            self._diagnostics.start()
        self._monitor = capacity.Monitor(policy, base, pressure, sample)
        self._monitor.start()
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            self._check()
            try:
                models = self._models(min(deadline, time.monotonic() + 1))
            except _HTTPError as error:
                if error.status != 503:
                    raise
            except InterruptedError:
                raise
            except (ConnectionError, TimeoutError):
                pass
            else:
                if self._alias not in models:
                    raise RuntimeError("The listening server does not own this GGUF session")
                if diagnostics and ready.wait(max(0, min(0.25, deadline - time.monotonic()))):
                    self.identity.update(evidence)
                    if self.offload:
                        layers = evidence.get("offloaded_layers")
                        self.identity["offload_verified"] = (
                            layers == 0 if self.offload == "cpu" else
                            bool(layers and layers == evidence.get("total_layers"))
                        )
                try:
                    props = self._json("/props", deadline=deadline)
                    settings = props.get("default_generation_settings") or {}
                    self._actual_context = _nonnegative(settings.get("n_ctx"))
                    self.identity["actual_context"] = self._actual_context
                except _HTTPError as error:
                    if error.status not in (404, 405):
                        raise
                return
            self._cancelled.wait(0.05)
        raise TimeoutError("Timed out loading GGUF model")


def _experiment_preflight(models, context, concurrency, kv_type, verified_context=0):
    """Reserve both weights and full F16 caches, even when requesting quantization."""
    from . import capacity, lab_local

    # llama.cpp aligns each slot's allocation. This is a conservative estimate
    # for dense attention and never establishes an engine-verified allocation.
    aligned = ((context + 255) // 256) * 256
    parts = []
    limits = []
    for metadata, _ in models:
        layout = lab_local._gguf_kv(metadata, concurrency)
        if not capacity.kv_bytes(layout, aligned):
            raise RuntimeError("GGUF cache experiment needs known attention dimensions for each model")
        parts.append(layout)
        limit = metadata.get(f"{metadata.get('general.architecture')}.context_length")
        if type(limit) is not int or limit <= 0:
            raise RuntimeError("GGUF cache experiment needs a known model context limit")
        limits.append(limit)
    target = dict(parts[0])
    if kv_type in ("q8_0", "q4_0"):
        if target["head_dim"] % 32:
            raise ValueError("Quantized GGUF K/V needs a head width divisible by 32")
        target.update(group_size=32, bits=8 if kv_type == "q8_0" else 4, scale_bytes=2)
    estimates = {"kv_estimate_bytes": capacity.kv_bytes(target, aligned), "kv_budget_type": "f16"}
    if len(parts) > 1:
        estimates["draft_kv_estimate_bytes"] = capacity.kv_bytes(parts[1], aligned)
    config = {
        "weights": sum(size for _, size in models),
        "kv": {"parts": parts, "verified": False},
        "max_context": min(limits),
    }
    return estimates, lab_local.preflight(config, aligned, verified_context=verified_context)


def _read_diagnostics(stream, evidence, ready):
    """Keep only typed startup evidence. Drain and discard every other byte."""
    draft = implementation = False
    cache_types = set()
    with stream:
        for line in iter(lambda: stream.readline(8192), b""):
            if ready.is_set():
                continue
            if b"common_speculative_init_result: loading draft model" in line:
                draft = True
            if not draft:
                layers = re.search(rb"load_tensors: offloaded (\d{1,5})/(\d{1,5}) layers to GPU", line)
                if layers:
                    evidence.update(offloaded_layers=int(layers[1]), total_layers=int(layers[2]))
                match = re.search(rb"llama_kv_cache: size = .*, K \((\w+)\):[^,]+, V \((\w+)\):", line)
                if match:
                    cache_types.update(match.groups())
                if re.search(rb"llama_context: flash_attn\s+= enabled", line):
                    evidence["flash_attention"] = True
            if b"adding speculative implementation 'draft-simple'" in line:
                implementation = True
            if implementation and b"speculative decoding context initialized" in line:
                evidence.update(draft_active=True, draft_source="llama-server.startup")
            if b"listening on http://" in line:
                if len(cache_types) == 1:
                    active = cache_types.pop().decode("ascii")
                    if active in KV_TYPES:
                        evidence.update(kv_active=active, kv_source="llama_kv_cache")
                ready.set()


def list_models(backend, url=None, timeout=10, *, anonymous=False):
    """Return model IDs. No probing of arbitrary interfaces or recursive directory scans."""
    if backend == "gguf":
        if url is not None:
            raise ValueError("GGUF discovery does not use URLs")
        models = set()
        for part in os.getenv("LOCALBENCH_GGUF_PATH", "").split(os.pathsep):
            if not part:
                continue
            root = Path(part).expanduser()
            for file in root.iterdir() if root.is_dir() else [root]:
                split = _SPLIT.fullmatch(file.name)
                if file.suffix.lower() == ".gguf" and file.is_file() and (not split or split[2] == "00001"):
                    models.add(str(file.absolute()))
        return sorted(models)
    with Client(backend, "discovery", url=url, timeout=timeout, anonymous=anonymous) as client:
        return client._models()


def _llama_server():
    override = os.getenv("LOCALBENCH_LLAMA_SERVER")
    if override:
        path = Path(override).expanduser()
    else:
        path = Path(sys.executable).resolve().parent.parent.parent / "llama" / "llama-server"
        if not path.is_file():
            path = Path(shutil.which("llama-server") or "")
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("No local llama-server. Set LOCALBENCH_LLAMA_SERVER to its absolute path")
    return str(path)


def _shards(path):
    if not path.is_absolute() or path.suffix.lower() != ".gguf":
        raise ValueError("Expected an absolute local .gguf path")
    split = _SPLIT.fullmatch(path.name)
    files = [path]
    if split:
        if split[2] != "00001" or not 1 <= int(split[3]) <= 4096:
            raise ValueError("Choose the first GGUF shard")
        files = [
            path.with_name(f"{split[1]}-{i:05d}-of-{split[3]}.gguf") for i in range(1, int(split[3]) + 1)
        ]
    if not all(p.is_file() for p in files):
        raise ValueError("Missing local GGUF model or shard")
    return files


def _gguf_metadata(file):
    """Read only scalar metadata, skipping tokenizer arrays and free-form text."""

    def read(fmt):
        return struct.unpack("<" + fmt, file.read(struct.calcsize("<" + fmt)))[0]

    def string(keep=False):
        size = read("Q")
        if size > (4096 if keep else 512 * 1024**2):
            raise ValueError("GGUF string exceeds limit")
        if keep:
            return file.read(size).decode()
        file.seek(size, 1)

    if file.read(4) != b"GGUF" or read("I") not in (2, 3):
        raise ValueError("Expected GGUF v2 or v3")
    tensors, entries = read("Q"), read("Q")
    if not tensors or entries > 65536:
        raise ValueError("Invalid GGUF header")
    kinds = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
    metadata = {}
    for _ in range(entries):
        key, kind = string(True), read("I")
        if kind == 8:
            val = string(key == "general.architecture")
            if val is not None:
                metadata[key] = val
        elif kind == 9:
            subtype, count = read("I"), read("Q")
            if count > 4_000_000:
                raise ValueError("GGUF array exceeds limit")
            if subtype == 8:
                for _ in range(count):
                    string()
            else:
                file.seek(count * struct.calcsize("<" + kinds[subtype]), 1)
        else:
            metadata[key] = read(kinds[kind])
    if file.tell() >= os.fstat(file.fileno()).st_size:
        raise ValueError("Missing GGUF payload")
    # Optional shape-only parameter count. Never use an untrusted metadata
    # value as a measured denominator or infer mixed bit widths from file size.
    metadata.pop("localbench.parameters", None)
    if 0 < tensors <= 250000:
        try:
            parameters = 0
            for _ in range(tensors):
                string()
                ndim = read("I")
                if not 1 <= ndim <= 4:
                    return metadata
                shape = [read("Q") for _ in range(ndim)]
                if not all(0 < d < 2**32 for d in shape):
                    return metadata
                parameters += math.prod(shape)
                read("I")
                read("Q")
            if file.tell() < os.fstat(file.fileno()).st_size and 0 < parameters < 10**15:
                metadata["localbench.parameters"] = parameters
        except (ValueError, OSError, struct.error):
            pass
    return metadata


def _inspect(paths, cancelled):
    digester = hashlib.sha256()
    size = parameters = 0
    for i, path in enumerate(paths):
        with path.open("rb") as file:
            try:
                current = _gguf_metadata(file)
            except (KeyError, UnicodeError, struct.error):
                raise ValueError("Malformed GGUF metadata") from None
            if current.get("split.count", len(paths)) != len(paths) or current.get("split.no", i) != i:
                raise ValueError("Inconsistent GGUF shard metadata")
            if not i:
                metadata = current
            parameters = (parameters + current["localbench.parameters"]
                          if parameters is not None and current.get("localbench.parameters") else None)
            file.seek(0)
            while data := file.read(4 * 1024**2):
                if cancelled.is_set():
                    raise InterruptedError("GGUF inspection cancelled")
                size += len(data)
                digester.update(data)
    metadata["localbench.parameters"] = parameters
    return metadata, size, digester.hexdigest()


def _supervise(command):
    """The managed process receives neither user input nor the parent environment."""
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL)

    def watch_parent():
        os.read(0, 1)  # EOF on cancellation, normal close or abrupt parent death
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()

    thread = threading.Thread(target=watch_parent, daemon=True)
    thread.start()
    child.wait()
    return 0 if not thread.is_alive() or child.returncode in (0, -15, -9) else 1


if __name__ == "__main__":
    sys.exit(_supervise(sys.argv[1:]))
