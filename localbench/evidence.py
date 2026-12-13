"""Strict, per-device capacity observations. A profile can only fill byte counts.

The operator supplies a provenance digest. LocalBench validates the binding,
not the authenticity of the external observation. No references are followed.
"""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

from .capacity import kv_bytes

_BYTES = ("resident", "read_buffer", "conversion", "overhead", "workspace_prefill",
          "workspace_decode", "gpu", "wired")
_ALLOW_ZERO = {"read_buffer", "conversion", "wired"}
_DEVICE = ("chip", "os", "physical", "metal", "wired_limit")
_SETTINGS = ("version", "options", "sampling", "preset", "python", "catalog", "same_document")
_HEX = re.compile(r"[0-9a-f]{64}")


def _known(value):
    return isinstance(value, str) and value.strip().lower() not in {"", "unknown", "未知"}


def _digest(value):
    return isinstance(value, str) and bool(_HEX.fullmatch(value)) and value != "0" * 64


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("容量证据存在重复字段")
        result[key] = value
    return result


def load(path) -> dict:
    document = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if not isinstance(document, dict) or not document:
        raise ValueError("容量证据文档为空或格式不符")
    return document


def _device(base):
    device = {k: base.get(k) for k in _DEVICE}
    if (not _known(device["chip"]) or not _known(device["os"])
            or not device["physical"] or not device["metal"]):
        raise ValueError("设备信息或 Metal 建议值缺失，无法绑定容量证据")
    return device


def _binding(plan, label, context):
    payload = {
        "config": plan["configs"][label],
        "device": _device(plan["baseline"]),
        "settings": {key: plan.get(key) for key in _SETTINGS},
        "label": label,
        "context": context,
    }
    canonical = json.dumps(payload, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _eligible(config, context):
    kv = config.get("kv") or {}
    if (config.get("managed") is not True or config.get("errors")
            or not _digest(config.get("digest"))
            or not _known(config.get("version")) or not _known(config.get("cache_policy"))
            or type(config.get("weights")) is not int or config["weights"] <= 0
            or type(config.get("max_context")) is not int
            or context > config["max_context"]
            or kv.get("verified") is not True or not kv_bytes(kv, context)):
        return False
    if config.get("backend") == "mlx":
        return config.get("engine") == "mlx" and _known(config.get("mlx_version"))
    if config.get("backend") == "ollama":
        runner = config.get("runner")
        return (runner in ("mlx", "llama.cpp", "llama") and runner == config.get("engine")
                and _digest(config.get("manifest_digest")))
    return False


def template(plan: dict) -> dict:
    """Return only eligible slots, with no invented capacity or provenance."""
    if plan.get("synthetic") is not False:
        raise ValueError("合成计划不使用本机容量证据")
    result = {}
    for label, cfg in plan["configs"].items():
        for n in sorted({8192, *plan["contexts"]}):
            if _eligible(cfg, n):
                result.setdefault(label, {})[str(n)] = {
                    "binding": _binding(plan, label, n),
                    "source_sha256": None,
                    **{key: cfg.get(key) for key in (*_BYTES, "wired_required")},
                }
    if not result:
        raise ValueError("没有可绑定档位，请核对本地模型、引擎、版本、上下文与 KV 布局")
    return {"v": 1, "profiles": result}


def _entry(entry, expected, weights):
    if not isinstance(entry, dict) or entry.keys() != expected.keys():
        raise ValueError("容量证据字段不符")
    if entry["binding"] != expected["binding"]:
        raise ValueError("容量证据与模型、设备、档位或运行选项不符")
    ref = entry["source_sha256"]
    if not _digest(ref):
        raise ValueError("需提供实测记录的 SHA-256 小写十六进制摘要")
    for field in _BYTES:
        value = entry[field]
        minimum = 0 if field in _ALLOW_ZERO else 1
        if type(value) is not int or not minimum <= value < 2**63:
            raise ValueError(f"{field} 必须为有效的整数字节数")
    if entry["resident"] < weights:
        raise ValueError("全驻留估计不得低于所选权重字节数")
    if type(entry["wired_required"]) is not bool or entry["wired_required"] != (entry["wired"] > 0):
        raise ValueError("锁定需求与字节数不一致")
    for key in (*_BYTES, "wired_required"):
        if expected[key] is not None and expected[key] != entry[key]:
            raise ValueError(f"容量证据不可覆盖已知的 {key}")
    return dict(entry)


def validate(plan: dict, document: dict) -> dict:
    """Allow subsets of slots. Each supplied entry must be complete."""
    if (not isinstance(document, dict) or set(document) != {"v", "profiles"}
            or type(document["v"]) is not int or document["v"] != 1
            or not isinstance(document["profiles"], dict) or not document["profiles"]):
        raise ValueError("容量证据文档格式或版本不符")
    allowed = template(plan)["profiles"]
    profiles = {}
    for label, rows in document["profiles"].items():
        if label not in allowed or not isinstance(rows, dict) or not rows:
            raise ValueError("容量证据配置不存在或未核实")
        profiles[label] = {}
        for key, entry in rows.items():
            if key not in allowed[label]:
                raise ValueError("容量证据档位不存在或未核实")
            profiles[label][key] = _entry(entry, allowed[label][key], plan["configs"][label]["weights"])
    return {"v": 1, "profiles": profiles}


def apply(plan: dict, label: str, context: int, base: dict) -> dict:
    """Supplement preflight inputs only. Keep the adapter snapshot intact."""
    cfg = deepcopy(plan["configs"][label])
    if plan.get("evidence") is None:
        return cfg
    if _device(base) != _device(plan["baseline"]):
        raise ValueError("设备或内存限制已变化，需重新核实容量证据")
    document = validate(plan, plan["evidence"])
    row = document["profiles"].get(label, {}).get(str(context))
    if row is not None:
        for key in (*_BYTES, "wired_required"):
            cfg[key] = row[key]
    return cfg
