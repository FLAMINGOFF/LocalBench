"""Private Ollama on a fresh IPv4 loopback port. No shared server, pulls or redirects."""

import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .process import DriftError, Managed, digest

LOCAL = "127.0.0.1"
STARTUP_TIMEOUT = 30


class UnsupportedService(RuntimeError):
    """The installed Ollama cannot establish required offline capabilities."""


def check_tag(name):
    if (not re.fullmatch(r"[\w.-]+(?:/[\w.-]+){0,2}(?::[\w.-]+)?", name)
            or re.search(r"(^|[-:/])cloud($|[-:/])", name, re.I)
            or set(name.split("/")) & {".", ".."}):
        raise ValueError("只接受已安装的 Ollama 本地标签")
    return name if ":" in name else name + ":latest"


def _local(item):
    if item.get("remote_model") or item.get("remote_host"):
        raise ValueError("拒绝远程转发")
    if item.get("error"):
        raise RuntimeError("Ollama 本地请求失败")
    return item


def _mirror(source, target):
    """Private manifest names and blob links; never prune the user's store."""
    blobs = target / "blobs"
    blobs.mkdir(parents=True)
    for path in (source / "blobs").glob("sha256-*"):
        if re.fullmatch("sha256-[0-9a-f]{64}", path.name) and path.is_file():
            (blobs / path.name).symlink_to(path.resolve())
    for name in ("manifests", "manifests-v2"):
        directory = source / name
        if directory.is_dir():
            for path in directory.glob("*/*/*/*"):
                if path.is_file() and path.stat().st_size <= 64 << 20:
                    copied = target / path.relative_to(source)
                    copied.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, copied)


def _hex(value):
    value = (value or "").removeprefix("sha256:")
    if not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("无有效本地摘要")
    return value


def _manifest(root, name, listed, selected):
    """Newer /api/tags can return a child digest. Also lock the named parent."""
    model, tag = check_tag(name).rsplit(":", 1)
    suffix = [*model.split("/"), tag]
    for directory in ("manifests-v2", "manifests"):
        for path in (root / directory).glob("*/*/*/*"):
            if list(path.parts[-len(suffix):]) != suffix:
                continue
            raw = path.read_bytes()
            parent = hashlib.sha256(raw).hexdigest()
            if listed not in (parent, selected):
                continue
            manifest = json.loads(raw)
            if parent == selected:
                return parent, manifest
            for child in manifest.get("manifests", []):
                if child.get("digest"):
                    if _hex(child["digest"]) != selected:
                        continue
                    blob = root / "blobs" / ("sha256-" + selected)
                    data = blob.read_bytes()
                else:
                    data = json.dumps(child, separators=(",", ":"), ensure_ascii=False).encode()
                if hashlib.sha256(data).hexdigest() == selected:
                    return parent, json.loads(data)
    raise ValueError("无法核实本地清单")


def _bytes(root, manifest):
    # Sum only distinct weight layers from the selected manifest and require
    # all its local components, even those that do not count towards weights.
    if "config" not in manifest or "layers" not in manifest:
        raise ValueError("未能确认可运行的本地子清单")
    weights = {}
    for layer in [manifest["config"], *manifest["layers"]]:
        key = _hex(layer["digest"])
        path = root / "blobs" / ("sha256-" + key)
        if not path.is_file() or path.stat().st_size != layer["size"]:
            raise ValueError("Ollama 组件缺失或大小不一致")
        if layer["mediaType"].rsplit(".", 1)[-1] in (
                "model", "projector", "adapter", "tensor", "weights", "draft"):
            weights[key] = layer["size"]
    if not weights:
        raise ValueError("Ollama 清单无可识别的权重")
    return sum(weights.values())


def _config(tag, show, version, root):
    _local(tag)
    _local(show)
    manifests = show.get("manifests", [])
    children = [m for m in manifests if m.get("selected")]
    if manifests and len(children) != 1:
        raise ValueError("未能确认唯一子清单")
    child = children[0] if children else {}
    tag_digest = _hex(tag["digest"])
    selected = _hex(child.get("digest", tag_digest))
    parent, manifest = _manifest(root, tag["name"], tag_digest, selected)
    details = show.get("details", {})
    runner = child.get("runner") or details.get("runner")
    info = show.get("model_info", {})
    template = {k: show.get(k) for k in ("template", "renderer", "system", "parser", "messages")}
    arch = info.get("general.architecture", details.get("family"))
    limits = [v for v in (info.get(f"{arch}.context_length"), details.get("context_length"),
                          show.get("serving_context_length")) if v]
    return dict(
        name=tag["name"], backend="ollama", engine=runner, runner=runner, managed=True,
        version=version, architecture=arch, digest=parent, api_digest=tag_digest,
        manifest_digest=selected,
        weights=_bytes(root, manifest), repository_bytes=tag.get("size"),
        format=child.get("format", details.get("format")), revision=None,
        template=digest(template) if any(template.values()) else None,
        tokenizer=None, quantization=details.get("quantization_level"),
        parameters_digest=digest(show.get("parameters")),
        kv=dict(layout="unknown", verified=False, bytes=2),
        max_context=min(limits) if limits else None, cache_policy="private-memory",
        errors=[] if "completion" in show.get("capabilities", ["completion"])
        else ["模型不支持文本生成"],
    )


class Ollama(Managed):
    directory = stream_socket = None

    def __init__(self, config, register):
        super().__init__(config, register)
        self.listening = threading.Event()
        self.offline = False
        self.started = False
        self.unload_thread = None
        self.released = True
        self.disk_cache_disabled = None
        self.observed = config.get("runner")
        self.reloads = 0
        self.cancel_lock = threading.Lock()

    def _logs(self):
        # Extract only capabilities. Raw logs may contain prompts or usernames.
        for line in self.proc.stderr:
            if b"Ollama cloud disabled: true" in line or b"OLLAMA_NO_CLOUD:true" in line:
                self.offline = True
            if b"reloading model" in line:
                self.reloads += 1
            if b"OLLAMA_KV_CACHE_DISK_SIZE:0" in line:
                self.disk_cache_disabled = True
            if f"Listening on {LOCAL}:{self.port} ".encode() in line:
                self.listening.set()

    @contextmanager
    def _http(self, path, payload=None, timeout=10):
        if self.proc.poll() is not None or not self.listening.is_set():
            raise ConnectionError("Ollama 专用进程已退出")
        # http.client never uses system proxy settings or follows redirects.
        connection = http.client.HTTPConnection(LOCAL, self.port, timeout=timeout)
        try:
            body = json.dumps(payload, ensure_ascii=False).encode() if payload else None
            connection.connect()
            if path == "chat":
                self.stream_socket = connection.sock
                self.check()
            connection.request("POST" if body else "GET", "/api/" + path, body=body,
                               headers={"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    if path in ("status", "version"):
                        raise UnsupportedService(f"Ollama 无法核实离线能力 · {path} HTTP {response.status}")
                    raise RuntimeError(f"Ollama {path} 返回 HTTP {response.status}")
                yield response
        finally:
            if path == "chat":
                self.stream_socket = None
            connection.close()

    def _api(self, path, payload=None, timeout=10):
        with self._http(path, payload, timeout) as response:
            return _local(json.load(response))

    def boot(self):
        self.check()
        executable = shutil.which("ollama")
        if not executable:
            raise ValueError("未找到本地 Ollama 可执行文件")
        source = Path(os.getenv("OLLAMA_MODELS", Path.home() / ".ollama/models")).expanduser()
        if not source.is_dir():
            raise ValueError("未找到 Ollama 本地模型目录")
        self.directory = tempfile.TemporaryDirectory(prefix="localbench-ollama-")
        home = Path(self.directory.name)
        self.root = home / "models"
        _mirror(source, self.root)
        with socket.socket() as reserve:
            reserve.bind((LOCAL, 0))
            self.port = reserve.getsockname()[1]
        self.launch(
            [executable, "serve"], dict(
                HOME=str(home), OLLAMA_MODELS=str(self.root), OLLAMA_NOPRUNE="1",
                OLLAMA_HOST=f"{LOCAL}:{self.port}", OLLAMA_NO_CLOUD="1",
                OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1",
                OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE="f16",
                OLLAMA_KV_CACHE_DISK_SIZE="0", OLLAMA_KV_CACHE_DIR=str(home / "cache"),
                OLLAMA_REMOTES=LOCAL,
            ), port=self.port, stderr=subprocess.PIPE,
        )
        self.reader = threading.Thread(target=self._logs, daemon=True)
        self.reader.start()
        until = time.monotonic() + STARTUP_TIMEOUT
        while not self.listening.wait(.05):
            self.check()
            if self.proc.poll() is not None:
                raise RuntimeError(f"专用 Ollama 提前退出 · {self.proc.returncode}")
            if time.monotonic() >= until:
                raise RuntimeError(f"无法确认专用 Ollama 回环监听 · 离线日志已核实={self.offline}")
        cloud = self._api("status").get("cloud") if self.offline else None
        if not isinstance(cloud, dict) or cloud.get("disabled") is not True:
            raise UnsupportedService("无法确认 Ollama 已离线")
        self.version = self._api("version").get("version")
        if not isinstance(self.version, str) or not self.version:
            raise UnsupportedService("无法确认 Ollama 版本")
        match = re.match(r"^(\d+)\.(\d+)\.(\d+)", self.version)
        self.no_truncation = bool(match and tuple(map(int, match.groups())) >= (0, 40, 0))

    def tags(self):
        for tag in self._api("tags")["models"]:
            try:
                check_tag(tag["name"])
                yield _local(tag)
            except ValueError:
                continue

    def inspect(self, name):
        canonical = check_tag(name)
        tag = next((t for t in self.tags() if check_tag(t["name"]) == canonical), None)
        if not tag:
            raise ValueError("未找到本地 Ollama 标签")
        show = self._api("show", {"model": tag["name"]}, timeout=60)
        return _config(tag, show, self.version, self.root)

    def start(self):
        started = time.monotonic_ns()
        self.boot()
        if self.inspect(self.config["name"]) != self.config:
            raise DriftError("Ollama 标签、子清单或引擎已变化")
        if self._api("ps")["models"]:
            raise DriftError("受管服务已有驻留模型")
        self.started = True
        return dict(startup_ns=time.monotonic_ns() - started, resident_before=False,
                    engine=self.config["engine"], offline=True, parallel=1, max_loaded=1,
                    flash_attention_requested=True, kv_requested="f16",
                    disk_cache_disabled=self.disk_cache_disabled,
                    shift_control=self.no_truncation, truncation_control=self.no_truncation)

    def count(self, text):
        # Ollama's public chat API has no template-aware token-count operation.
        raise NotImplementedError("当前 Ollama 无独立模板分词证据")

    def _resident(self):
        rows = self._api("ps", timeout=1)["models"]
        if not rows:
            return None
        row = rows[0]
        if (len(rows) != 1 or check_tag(row["name"]) != check_tag(self.config["name"])
                or _hex(row["digest"]) != self.config["manifest_digest"]
                or self.observed and self.observed != row.get("runner")):
            raise DriftError("Ollama 驻留模型或 runner 与清单不符")
        self.observed = row.get("runner")
        return row

    def generate(self, prompt, options):
        self.check()
        ctx = options["context"]
        payload = dict(
            model=self.config["name"], messages=[dict(role="user", content=prompt)],
            stream=True, keep_alive="30m", think=options.get("think", False),
            options=dict(num_ctx=ctx, num_predict=options["max_tokens"], seed=options["seed"],
                         temperature=options["temperature"], top_p=options.get("top_p", 1.0),
                         top_k=options.get("top_k", 0), num_batch=options["prefill_step_size"]),
        )
        if self.config["runner"]:
            payload["runner"] = self.config["runner"]
        if self.no_truncation:
            payload.update(truncate=False, shift=False)
        thought = False
        separable = True
        reloads_before = self.reloads
        with self._http("chat", payload, options["timeout"]) as response:
            for line in response:
                self.check()
                reply = _local(json.loads(line))
                msg = reply.get("message", {})
                if msg.get("thinking"):
                    thought = True
                    yield dict(type="thinking", text=msg["thinking"])
                if msg.get("content"):
                    if "<think>" in msg["content"] or "<|channel|>" in msg["content"]:
                        separable = False
                    yield dict(type="text", text=msg["content"])
                if reply.get("done") is True:
                    break
            else:
                raise ConnectionError("Ollama 断流，未收到完成事件")
        yield dict(type="stream_end")
        row = self._resident()
        if not row or row.get("context_length") not in (None, ctx):
            raise DriftError("Ollama 未驻留或实际上下文有变化")
        values = {key: reply.get(key) for key in (
            "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration",
            "load_duration", "total_duration", "done_reason")}
        yield dict(
            type="done", **values, token_aligned=False,
            truncated=reply.get("truncated"), context=row.get("context_length"),
            engine=row.get("runner"), runner=row.get("runner"),
            manifest_digest=row["digest"], size_vram=row.get("size_vram"),
            size=row.get("size"), cache_hits=reply.get("prompt_eval_cached_count"),
            think=thought, text_separable=separable, reload_log=self.reloads > reloads_before,
        )

    def _unload(self):
        try:
            if self._resident() is None:
                return
            self._api("generate", dict(model=self.config["name"], keep_alive=0), timeout=1)
            until = time.monotonic() + 4
            while self._resident() is not None:
                if time.monotonic() >= until:
                    self.released = False
                    return
                time.sleep(.1)
        except (RuntimeError, OSError, KeyError, ValueError, http.client.HTTPException):
            self.released = False

    def cancel(self):
        if not self.cancel_lock.acquire(blocking=False):
            return
        try:
            if self.cancelled.is_set():
                return
            self.cancelled.set()
            stream = self.stream_socket
            if stream:
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            if self.started:
                self.unload_thread = threading.Thread(target=self._unload, daemon=True)
                self.unload_thread.start()
            elif self.proc:
                self.proc.terminate()
        finally:
            self.cancel_lock.release()

    def close(self):
        # Cancellation may race a socket read returning on the main thread.
        with self.cancel_lock:
            thread, started = self.unload_thread, self.started
            self.started = False
        if thread:
            thread.join(timeout=5)
            if thread.is_alive():
                self.released = False
        elif started:
            self._unload()
        exited = self.terminate()
        if hasattr(self, "reader"):
            self.reader.join(timeout=1)
            if self.reader.is_alive():
                return False
        if self.proc and self.proc.stderr:
            self.proc.stderr.close()
        if self.directory:
            self.directory.cleanup()
        return exited and self.released
