"""MLX-LM metadata and the private, local-files-only worker transport."""

import hashlib
import json
import math
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path

from .process import DriftError, Managed, digest


def _version(package):
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _read(path):
    if not path.is_file():
        raise ValueError(f"缺少本地模型文件 {path.name}")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("模型配置无效")
    return data


def _identity(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size]


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _files(root):
    index = root / "model.safetensors.index.json"
    mapping = {}
    if index.exists():
        mapping = _read(index).get("weight_map")
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError("权重索引无效")
        names = sorted(set(mapping.values()))
    else:
        names = ["model.safetensors"]
    for name in names:
        if not re.fullmatch(r"model[\w.-]*\.safetensors", name):
            raise ValueError("索引包含非本地或不支持的分片")
        if not (root / name).is_file() or not (root / name).stat().st_size:
            raise ValueError(f"权重分片缺失 {name}")
    return names, mapping


def _tensors(root, shards, mapping):
    """Inspect headers without importing MLX or allocating an array."""
    precision = {}
    seen = {}
    auxiliary = 0
    for name in shards:
        path = root / name
        with path.open("rb") as src:
            size = int.from_bytes(src.read(8), "little")
            if not 0 < size <= 100_000_000 or size + 8 > path.stat().st_size:
                raise ValueError("safetensors 头部无效")
            tensors = json.loads(src.read(size))
        tensors.pop("__metadata__", None)
        offsets = []
        for key, spec in tensors.items():
            if key in seen:
                raise ValueError("权重分片包含重复张量")
            seen[key] = name
            lo, hi = spec["data_offsets"]
            dtype = spec["dtype"]
            length = hi - lo
            offsets.append((lo, hi))
            width = re.fullmatch(r"(?:F|BF|I|U)(8|16|32|64)", dtype)
            if width and math.prod(spec["shape"]) * int(width[1]) != length * 8:
                raise ValueError("权重精度与张量大小不匹配")
            precision[dtype] = precision.get(dtype, 0) + length
            if key.endswith((".scales", ".biases", ".qzeros", ".zero_point")):
                auxiliary += length
        cursor = 0
        for lo, hi in sorted(offsets):
            if lo != cursor or hi < lo:
                raise ValueError("张量偏移重叠或缺失")
            cursor = hi
        if not cursor or cursor + size + 8 != path.stat().st_size:
            raise ValueError("权重张量数据不完整")
    if mapping and any(seen.get(k) != v for k, v in mapping.items()):
        raise ValueError("本地张量与分片索引不一致")
    return dict(dtype_bytes=precision, quantization_auxiliary_bytes=auxiliary, count=len(seen))


def _kv(config, arch, version):
    # These are layout-specific estimates. Do not infer MLA from a model name.
    layers = config.get("num_hidden_layers")
    heads = config.get("num_attention_heads")
    kv = config.get("num_key_value_heads", heads)
    dim = config.get("head_dim")
    if not dim and heads and config.get("hidden_size"):
        dim = config["hidden_size"] // heads
    dtype = config.get("dtype") or config.get("torch_dtype")
    width = {"float16": 2, "bfloat16": 2, "float32": 4}.get(dtype)
    result = dict(layers=layers, bytes=width or 2, layout="unknown", verified=False)
    if config.get("sliding_window") or config.get("layer_types"):
        return result
    if config.get("kv_lora_rank") and config.get("qk_rope_head_dim"):
        if version == "0.32.2" and arch in ("glm4_moe_lite", "deepseek_v3", "kimi_k25"):
            result.update(layout="mla", kv_lora_rank=config["kv_lora_rank"],
                          qk_rope_head_dim=config["qk_rope_head_dim"], verified=bool(width))
    elif arch in ("llama", "qwen2", "qwen3", "qwen3_moe", "mistral") and kv and dim:
        result.update(layout="gqa" if kv != heads else "mha", heads=kv, head_dim=dim,
                      verified=bool(width and version == "0.32.2"))
    return result


def inspect_mlx(root):
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("MLX 仅接受已存在的本地绝对路径")
    root = root.resolve()
    model = _read(root / "config.json")
    tokenizer = _read(root / "tokenizer_config.json")
    arch = model.get("model_type", "")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", arch):
        raise ValueError("缺少有效的本地模型架构")
    if any(item.get(key) for item in (model, tokenizer) for key in ("auto_map", "model_file")):
        raise ValueError("拒绝需要自定义代码的模型或分词器")
    if not any((root / name).is_file() for name in
               ("tokenizer.json", "tokenizer.model", "tiktoken.model", "vocab.json", "vocab.txt")):
        raise ValueError("分词器文件缺失")
    shards, mapping = _files(root)
    tensors = _tensors(root, shards, mapping)
    # Only files that can influence this invocation enter the worker directory.
    files = {p.name: _sha(p) for p in root.iterdir()
             if p.is_file() and (p.name in shards or p.name in (
                 "config.json", "generation_config.json", "model.safetensors.index.json",
                 "vocab.json", "vocab.txt", "merges.txt", "added_tokens.json",
                 "special_tokens_map.json", "tiktoken.model", "chat_template.jinja",
             ) or p.name.startswith("tokenizer") and p.suffix in (".json", ".model", ".tiktoken"))}
    text = model.get("text_config") or model
    metadata_quant = model.get("quantization") or model.get("quantization_config") or {}
    quant = {key: metadata_quant[key] for key in ("bits", "group_size", "mode", "quant_method")
             if key in metadata_quant}
    version = _version("mlx-lm")
    errors = []
    if not version or not _version("mlx"):
        errors.append("本机缺少 MLX 或 MLX-LM")
    elif not any(str(p) == f"mlx_lm/models/{arch}.py" for p in metadata.files("mlx-lm") or ()):
        # MLX-LM maps a small number of model types to an existing architecture.
        remap = {"mistral", "llava", "phi-msft", "falcon_mamba", "joyai_llm_flash",
                 "kimi_k2", "qwen2_5_vl", "minimax_m2", "iquestcoder", "xverse",
                 "gemma4_unified", "deepseek_v41_text", "bailing_hybrid"}
        if arch not in remap:
            errors.append("当前 MLX-LM 未提供此架构")
    token_files = {k: v for k, v in files.items()
                   if k not in shards and k not in ("config.json", "model.safetensors.index.json",
                                                   "generation_config.json", "chat_template.jinja")}
    template = files.get("chat_template.jinja") or tokenizer.get("chat_template")
    return dict(
        name=str(root), backend="mlx", managed=True, engine="mlx", version=version,
        mlx_version=_version("mlx"), architecture=arch, format="safetensors",
        experts=text.get("num_experts", text.get("n_routed_experts", text.get("num_local_experts"))),
        experts_per_token=text.get("num_experts_per_tok"),
        digest=digest(files), files=files, stat={k: _identity(root / k) for k in files},
        shards={k: files[k] for k in shards}, quantization_digest=digest(metadata_quant),
        revision=root.name if root.parent.name == "snapshots" else model.get("_commit_hash"),
        tokenizer=digest(token_files), template=digest(template) if template else None,
        quantization=quant, bits=quant.get("bits"), group_size=quant.get("group_size"),
        quantization_family=(quant.get("mode") or quant.get("quant_method")
                             or ("affine" if quant and model.get("quantization") else None)),
        weights=sum((root / n).stat().st_size for n in shards), tensors=tensors,
        repository_bytes=sum(p.stat().st_size for p in root.iterdir() if p.is_file()),
        max_context=text.get("max_position_embeddings"),
        sliding_window=text.get("sliding_window") if text.get("use_sliding_window", True) else None,
        cache_policy="fresh-per-request", kv=_kv(text, arch, version),
        errors=errors, wired_required=False, wired=0,
    )


def discover_mlx():
    roots = set()
    for entry in os.environ.get("LOCALBENCH_MLX_PATH", "").split(os.pathsep):
        if entry and (root := Path(entry).expanduser()).is_dir():
            roots.add(root)
            roots.update(root.iterdir())
    hub = Path(os.getenv("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"
    roots.update(hub.glob("models--*/snapshots/*"))
    return [dict(name=str(root.resolve()), backend="mlx") for root in sorted(roots)
            if (root / "config.json").is_file() and any(root.glob("model*.safetensors"))]


class MLX(Managed):
    stream = conn = directory = None

    def _read(self):
        self.check()
        line = self.stream.readline()
        if not line:
            raise ConnectionError("MLX 子进程断流")
        data = json.loads(line)
        if data["type"] == "error":
            raise RuntimeError("MLX " + data["code"])
        return data

    def _send(self, **data):
        self.check()
        self.conn.sendall((json.dumps(data, ensure_ascii=False) + "\n").encode())

    def start(self):
        self.check()
        started = time.monotonic_ns()
        root = Path(self.config["name"])
        if self.config.get("errors"):
            raise ValueError("MLX 运行环境未通过预检")
        # Bind exactly the files in the freshly verified snapshot. MLX-LM itself
        # uses a filesystem glob and would also load stale/unselected shards.
        self.directory = tempfile.TemporaryDirectory(prefix="localbench-mlx-")
        target = Path(self.directory.name)
        for name in self.config["files"]:
            if Path(name).name != name or name in (".", ".."):
                raise DriftError("MLX 文件名不合法")
            if _identity(root / name) != self.config["stat"][name]:
                raise DriftError("MLX 模型、模板或分词器在预检后发生改变")
            (target / name).symlink_to(root / name)
        self.conn, child = socket.socketpair()
        self.conn.settimeout(900)
        self.stream = self.conn.makefile("rb")
        with child:
            self.launch(
                [sys.executable, "-I", "-B", "-u", str(Path(__file__).with_name("worker.py")),
                 str(child.fileno()), str(target)],
                dict(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                     HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false",
                     HOME=str(target), HF_HOME=str(target / "hf")),
                stderr=subprocess.DEVNULL, pass_fds=(child.fileno(),),
            )
        data = self._read()
        if data.pop("type") != "ready":
            raise RuntimeError("MLX 进程协议异常")
        return dict(**data, engine="mlx", resident_before=False,
                    startup_ns=time.monotonic_ns() - started)

    def count(self, text, *, think=False):
        self._send(command="count", text=text, options={"think": think})
        return self._read()["count"]

    def generate(self, prompt, options):
        self.conn.settimeout(options["timeout"])
        self._send(command="generate", text=prompt, options=options)
        while True:
            data = self._read()
            if data["type"] == "done" and (window := self.config.get("sliding_window")):
                if options["context"] > window:
                    data.update(truncated=None, sliding_window=window)
            yield data
            if data["type"] == "done":
                return

    def cancel(self):
        self.cancelled.set()
        if self.conn:
            try:
                self.conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self.proc:
            self.proc.terminate()

    def close(self):
        released = self.terminate()
        if self.stream:
            self.stream.close()
        if self.conn:
            self.conn.close()
        if self.directory:
            self.directory.cleanup()
        return released
