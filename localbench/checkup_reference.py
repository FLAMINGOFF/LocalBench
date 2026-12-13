"""A single immutable, explicitly installed cross-device language model reference."""

from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import stat
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

REPO = "Qwen/Qwen2.5-0.5B-Instruct-GGUF"
REVISION = "9217f5db79a29953eb74d5343926648285ec7e67"
FILE = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
SIZE = 491400032
DIGEST = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
URL = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{FILE}"
REFERENCE = {"id": "LocalBench-Qwen2.5-0.5B-Q4_K_M-1", "repo": REPO, "revision": REVISION,
             "filename": FILE, "bytes": SIZE, "sha256": DIGEST, "url": URL,
             "license": "Apache-2.0", "license_url": f"https://huggingface.co/{REPO}/blob/{REVISION}/LICENSE"}


def path_for(home: Path, path: str | Path | None):
    return (Path(path).expanduser() if path else home / "models" / FILE).absolute()


class _HTTPS(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        host = dest.hostname or ""
        if (dest.scheme != "https" or dest.port not in (None, 443) or dest.username is not None
                or dest.password is not None or not (host == "huggingface.co" or
                                                      host.endswith((".huggingface.co", ".hf.co")))):
            raise ValueError("Unexpected reference download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(path.parent).free < SIZE + 256 * 1024**2:
        raise ValueError("Not enough disk space for the verified reference model")
    request = urllib.request.Request(URL, headers={"Accept-Encoding": "identity", "User-Agent": "LocalBench/0.7"})
    sha, total = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".localbench-") as stream:
        try:
            with urllib.request.build_opener(_HTTPS()).open(request, timeout=45) as response:
                if response.status != 200 or int(response.headers.get("Content-Length", SIZE)) != SIZE:
                    raise ValueError("Unexpected reference response or byte count")
                while block := response.read(2 * 1024**2):
                    total += len(block)
                    if total > SIZE:
                        raise ValueError("Reference response exceeds pinned size")
                    stream.write(block)
                    sha.update(block)
        except (OSError, http.client.HTTPException):
            raise ValueError("Reference download failed. Check connectivity or supply the local GGUF.") from None
        if total != SIZE or sha.hexdigest() != DIGEST:
            raise ValueError("Reference model failed size or SHA-256 verification")
        stream.flush()
        os.fsync(stream.fileno())
        # Atomic no-clobber installation on the same filesystem.
        os.link(stream.name, path)


def inspect(home, *, path=None, download=False):
    target = path_for(home, path)
    if target.suffix.lower() != ".gguf" or target.is_symlink():
        raise ValueError("Select a regular .gguf file")
    verified = False
    if target.exists():
        info = target.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Expected a regular reference file")
        if info.st_size == SIZE:
            with target.open("rb") as stream:
                verified = hashlib.file_digest(stream, "sha256").hexdigest() == DIGEST
        if download and not verified:
            raise ValueError("An existing file differs from the reference. Choose another destination.")
    elif download:
        _download(target)
        verified = True
    return {**REFERENCE, "path": str(target), "installed": target.exists(), "verified": verified}


def configure(args, home):
    if not args.standard_reference:
        return
    if (args.mode != "standard" or args.hardware_only or args.backend not in (None, "gguf")
            or args.reference not in (None, DIGEST) or args.agent_mode not in ("auto", "portable")):
        raise ValueError("The standard reference requires standard mode, GGUF and portable tools")
    path = path_for(home, args.model)
    if not path.is_file() or path.suffix.lower() != ".gguf" or path.stat().st_size != SIZE:
        raise ValueError("Missing fixed reference. Supply --model FILE.gguf or run standard-model --download.")
    # Do not read the file twice. The managed runner verifies expected_digest
    # against the complete bytes before any load, including each subsequent tier.
    args.backend, args.model, args.reference, args.agent_mode = "gguf", str(path), DIGEST, "portable"
