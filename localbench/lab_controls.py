"""Foreground-only controls and private, explicitly requested review records."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path


class Control:
    """Read single ASCII commands. Never delete or modify the controller's file."""

    def __init__(self, path):
        self.path = Path(path).expanduser().absolute() if path else None
        self.seen = None
        self.pauses = 0

    def _read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_size > 32
                or info.st_mode & 0o022
            ):
                raise ValueError("Use a private, user-owned control file")
            key = info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns
            if self.seen == key:
                return None
            command = file.read(33).strip()
            if not command:
                return None
            if command not in (b"pause", b"resume", b"skip"):
                raise ValueError("Unknown control command")
            self.seen = key
            return command

    def boundary(self, cancelled, emit, **fields):
        if self.path is None:
            return False
        command = self._read()
        if command == b"pause":
            self.pauses += 1
            emit(phase="paused", **fields)
            while not cancelled.wait(0.15):
                command = self._read()
                if command in (b"resume", b"skip"):
                    emit(phase="resumed", **fields)
                    break
        if command == b"skip":
            emit(phase="skipped", **fields)
            return True
        return False


def _text(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, allow_nan=False)
    # Never traverse the messages or media arrays. Also remove inline data
    # URLs and long base64 runs if a provider echoes them as plain text.
    value = re.sub(r"(?i)data:[^\s,]{0,120};base64,[a-z0-9+/=]+", "[media]", value)
    return re.sub(r"[A-Za-z0-9+/]{4096,}={0,2}", "[media]", value)


class Reviews:
    """Create one non-overwriting owner-only file, apart from the Lab database."""

    def __init__(self, home, run):
        folder = Path(home or os.getenv("LOCALBENCH_HOME", "~/.localbench")).expanduser() / "reviews"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ValueError("Expected a private review directory")
            self.fd = os.open(
                f"{run}.jsonl", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
        finally:
            os.close(fd)
        self.run = run

    def close(self):
        os.close(self.fd)

    def record(self, row, job, case, sample, answer):
        info = {k: sample[k] for k in ("id", "digest", "repeat", "seed", "status", "reason", "details")}
        info.update({k: case.get(k) for k in ("rubric", "language", "difficulty")})
        info.update(
            run=self.run,
            row=row,
            model=job.display,
            suite=case["suite"],
            prompt=_text(case["prompt"]),
            reference=_text(case.get("expected")),
            response=_text(answer),
            explanation=_text(case.get("explanation")),
            tool_calls=json.loads(_text(sample.get("_tool_calls", []))),
        )
        raw = memoryview((json.dumps(info, ensure_ascii=False, allow_nan=False) + "\n").encode())
        while raw:
            count = os.write(self.fd, raw)
            if count <= 0:
                raise OSError("Could not save private review")
            raw = raw[count:]
