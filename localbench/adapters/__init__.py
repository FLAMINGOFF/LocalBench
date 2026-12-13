"""Adapters only accept existing local model paths or tags."""

from contextlib import contextmanager
from pathlib import Path

from .mlx import MLX, discover_mlx, inspect_mlx
from .ollama import Ollama, UnsupportedService, check_tag
from .process import DriftError, recover

__all__ = ["discover", "inspect_model", "open_backend", "recover", "DriftError"]


@contextmanager
def _metadata():
    service = Ollama({"backend": "ollama"}, lambda resource: None)
    try:
        service.boot()
        yield service
    finally:
        if not service.close():
            raise RuntimeError("Ollama 元数据服务释放失败")


def discover():
    models = discover_mlx()
    try:
        with _metadata() as service:
            models.extend(dict(backend="ollama", name=tag["name"]) for tag in service.tags())
    except (ValueError, OSError, UnsupportedService):
        # An absent or incompatible Ollama must not hide available MLX models.
        pass
    return models


def inspect_model(name):
    path = Path(name)
    if path.is_absolute():
        return inspect_mlx(path)
    check_tag(name)
    with _metadata() as service:
        return service.inspect(name)


def open_backend(config, register):
    return {"mlx": MLX, "ollama": Ollama}[config["backend"]](config, register)
