"""Ownership checks shared by the two local inference processes."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import psutil


class DriftError(RuntimeError):
    """An observed model, runtime or context differs from the locked version."""


def digest(obj):
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _owned(resource):
    # No match, including PID re-use, must never grant permission to signal.
    p = psutil.Process(resource["pid"])
    if (not resource.get("token") or p.create_time() != resource["create_time"]
            or p.environ().get("LOCALBENCH_TOKEN") != resource["token"]):
        raise psutil.AccessDenied(p.pid)
    return p


def _stop(processes):
    # psutil verifies start time again on terminate/kill.
    for p in processes:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, remaining = psutil.wait_procs(processes, timeout=5)
    for p in remaining:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    return not psutil.wait_procs(remaining, timeout=2)[1]


def recover(resource):
    """Only reap a previous, identifiable private worker and its own children."""
    if resource.get("kind") not in ("mlx", "ollama"):
        return False
    try:
        p = _owned(resource)
        return _stop([*p.children(recursive=True), p])
    except psutil.ZombieProcess:
        return False
    except psutil.NoSuchProcess:
        return True
    except (psutil.Error, OSError, KeyError, ValueError, TypeError):
        return False


class Managed:
    def __init__(self, config, register):
        self.config, self.register = config, register
        self.cancelled = threading.Event()
        self.proc = None
        self.resource = None
        self.guard = None

    def check(self):
        if self.cancelled.is_set():
            raise InterruptedError("推理已取消")

    def launch(self, argv, env, *, port=None, **kwargs):
        self.check()
        token = secrets.token_hex(24)
        # Never pass API credentials, proxy or arbitrary Python paths to workers.
        env["LOCALBENCH_TOKEN"] = token
        env["PATH"] = os.environ.get("PATH", os.defpath)
        self.proc = subprocess.Popen(
            argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            start_new_session=True, **kwargs,
        )
        self.resource = {
            "kind": self.config["backend"], "pid": self.proc.pid, "port": port,
            "create_time": psutil.Process(self.proc.pid).create_time(), "token": token,
        }
        # macOS has no parent-death signal. A private pipe gets EOF even on
        # SIGKILL, including during the metadata-only Ollama probes.
        folder = Path(self.directory.name)
        # Keep the bundled interpreter isolated. A developer's CLI may rely
        # on psutil from the user site. Neither child should write into the app.
        isolation = "-I" if sys.flags.isolated else "-P"
        self.guard = subprocess.Popen(
            [sys.executable, isolation, "-B", __file__], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, env={"TMPDIR": tempfile.gettempdir()},
        )
        message = dict(resource=self.resource, folder=folder.name, inode=folder.stat().st_ino)
        self.guard.stdin.write(json.dumps(message).encode() + b"\n")
        self.guard.stdin.flush()
        self.register(self.resource)
        self.check()

    def terminate(self):
        success = self._terminate_worker()
        if self.guard and self.guard.poll() is None:
            try:
                self.guard.communicate(input=b"ack" if success else None, timeout=8)
            except subprocess.TimeoutExpired:
                self.guard.kill()
                self.guard.wait()
                return False
        return success and (not self.guard or self.guard.returncode == 0)

    def _terminate_worker(self):
        if not self.proc or self.proc.poll() is not None:
            return True
        try:
            # A live Popen child PID cannot be re-used until it has been waited.
            process = psutil.Process(self.proc.pid)
            children = process.children(recursive=True)
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
            return _stop(children)
        except (psutil.Error, OSError, subprocess.TimeoutExpired):
            return False


def _guard():
    """Reap only a token-matched worker and this invocation's scratch directory."""
    message = json.loads(sys.stdin.buffer.readline())
    if sys.stdin.buffer.read(3) == b"ack":
        return 0
    if not recover(message["resource"]):
        return 1
    folder = Path(tempfile.gettempdir()) / message["folder"]
    if (folder.name == message["folder"] and folder.name.startswith("localbench-")
            and folder.is_dir() and not folder.is_symlink()
            and folder.stat().st_ino == message["inode"]):
        shutil.rmtree(folder)
    return 0


if __name__ == "__main__":
    sys.exit(_guard())
