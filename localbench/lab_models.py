"""Explicit model selection and conservative, name-based quantization discovery."""
from pathlib import Path
import re

from . import adapters, endpoints

SERVICES = ("lmstudio", "llama.cpp", "omlx", "openai", "ollama-api")
BACKENDS = ("demo", "mlx", "ollama", "gguf", *SERVICES)
# Remove known precision markers only. Keep architecture, parameter count,
# fine-tune, revision, and context identifiers in the comparison key.
_QUANT = re.compile(
    r"(?<![a-z0-9])(?:i?q[1-8](?:[_-](?:k|[0-9]|xxs|xs|s|m|l|xl|nl|v[0-9]))*"
    r"|(?:bf|fp?|int)(?:4|8|16|32)|[1-8][-_]?bits?)(?![a-z0-9])", re.I)
_SHARD = re.compile(r"-(\d{5})-of-\d{5}\.gguf$", re.I)


def discover(backend, url=None):
    if backend in SERVICES:
        return endpoints.list_models(backend, url=url)
    if url:
        raise ValueError("该后端不接受服务地址")
    if backend == "demo":
        return ["demo:a", "demo:b"]
    if backend == "gguf":
        return endpoints.list_models(backend)
    found = adapters.discover_mlx() if backend == "mlx" else adapters.discover()
    return [item["name"] for item in found if item["backend"] == backend]


def label(backend, model):
    if backend == "mlx":
        path = Path(model)
        if path.parent.name == "snapshots" and path.parents[1].name.startswith("models--"):
            return path.parents[1].name[8:].replace("--", "/")
        return path.name
    return Path(model).name if backend == "gguf" else model


def family(name):
    name = _SHARD.sub("", name.lower()).removesuffix(".gguf")
    return re.sub(r"[-_.:]+", "-", _QUANT.sub("", name)).strip("-")


def precision(name):
    match = _QUANT.search(name)
    return match[0] if match else None


def select(backend, models, url, sweep):
    if backend not in SERVICES and url is not None:
        raise ValueError("仅本机兼容服务接受 --url")
    if any(not m.strip() or len(m) > 4096 or any(ord(c) < 32 for c in m) for m in models):
        raise ValueError("无效模型名")
    if backend == "demo" and not set(models) <= {"demo:a", "demo:b"}:
        raise ValueError("合成回放请选择 demo:a 或 demo:b")
    if backend in ("mlx", "gguf"):
        models = [str(Path(m).expanduser().absolute()) for m in models]
    models = list(dict.fromkeys(models))
    if sweep:
        first = label(backend, models[0])
        if backend == "demo":
            candidates = discover(backend)
        else:
            key = family(first)
            if not key or any(family(label(backend, m)) != key for m in models):
                raise ValueError("量化对比需要同一模型及参数规模")
            if backend in ("gguf", "mlx"):
                parent = Path(models[0]).parent
                if backend == "gguf":
                    available = [str(p) for p in parent.iterdir() if p.suffix.lower() == ".gguf"
                                 and p.is_file() and (not (s := _SHARD.search(p.name)) or s[1] == "00001")]
                elif parent.name == "snapshots":
                    available = discover(backend)
                else:
                    available = [str(p) for p in parent.iterdir() if (p / "config.json").is_file()
                                 and any(p.glob("model*.safetensors"))]
            else:
                available = discover(backend, url)
            candidates = [m for m in available if family(label(backend, m)) == key
                          and precision(label(backend, m))]
        models.extend(m for m in sorted(set(candidates)) if m not in models)
        if len(models) < 2:
            raise ValueError("未发现同名同规模的其他量化版本，请检查模型名或手动选择多个模型")
    if len(models) > 64:
        raise ValueError("请一次选择至多 64 个模型")
    if len(set(label(backend, m) for m in models)) != len(models):
        raise ValueError("存在同名模型，请分别运行或分配唯一名称")
    return models
