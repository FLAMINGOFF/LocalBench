"""Optional detached Ed25519 proofs. Trust is explicit and local to the reader."""
from __future__ import annotations

import base64
import hashlib
import os
import stat
from pathlib import Path

try:
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
except ImportError:  # An incomplete source install may still read unsigned results.
    Ed25519PublicKey = None

# No signer ships with implicit trust. Future releases can pin reviewed fingerprints.
RELEASE_KEYS: frozenset[str] = frozenset()
_DOMAIN = b"LocalBench community v3\x00"


def _encode(raw):
    return base64.b64encode(raw).decode("ascii")


def sign(path: Path, digest: str) -> dict:
    if Ed25519PublicKey is None:
        raise ValueError("Ed25519 需要安装 cryptography>=42")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 16384:
            raise ValueError("请使用仅限当前用户读取的 Ed25519 PEM 私钥文件（chmod 600）")
        pem = file.read(16385)
    try:
        key = load_pem_private_key(pem, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise ValueError("无法读取 Ed25519 私钥") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("仅支持 Ed25519 私钥")
    return {"key": _encode(key.public_key().public_bytes_raw()),
            "sig": _encode(key.sign(_DOMAIN + bytes.fromhex(digest)))}


def verify(entry: dict) -> str:
    """Verify the signed measurement ID and check the signer against local pins."""
    if entry["v"] < 3:
        return "legacy"
    signature = entry["signature"]
    if signature is None:
        return "unsigned"
    if not isinstance(signature, dict) or signature.keys() != {"key", "sig"}:
        return "invalid"
    if not all(isinstance(signature[k], str) and len(signature[k]) == n for k, n in (("key", 44), ("sig", 88))):
        return "invalid"
    try:
        key, sig = (base64.b64decode(signature[k], validate=True) for k in ("key", "sig"))
    except ValueError:
        return "invalid"
    if len(key) != 32 or len(sig) != 64 or _encode(key) != signature["key"] or _encode(sig) != signature["sig"]:
        return "invalid"
    if Ed25519PublicKey is None:
        return "unavailable"
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(sig, _DOMAIN + bytes.fromhex(entry["id"]))
    except (InvalidSignature, ValueError):
        return "invalid"
    fingerprints = {k.strip().lower() for k in os.environ.get("LOCALBENCH_TRUSTED_KEYS", "").split(",")}
    return "trusted" if hashlib.sha256(key).hexdigest() in RELEASE_KEYS | fingerprints else "signed"
