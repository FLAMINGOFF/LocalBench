"""Public Python API for the installed CLI and versioned public data.

The client does not mutate os.environ, load model bindings into the caller, or
open a network connection. Only PublicBoard with no local mirror uses HTTPS.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable


class BenchError(RuntimeError):
    """An unsuccessful CLI call, including the final run state for recovery."""

    def __init__(self, returncode: int, result):
        self.returncode, self.result = returncode, result
        reason = result.get("error") or result.get("reason") or result.get("status")
        super().__init__(reason or f"LocalBench exited with code {returncode}")


class LocalBench:
    def __init__(self, home: str | Path | None = None, *, executable: str | Path | None = None):
        self.home = Path(home).expanduser().absolute() if home is not None else None
        self._cli = [str(Path(executable).expanduser().absolute())] if executable else [
            sys.executable, *(["-I", "-B"] if sys.flags.isolated else []), "-m", "localbench"
        ]

    def call(self, *args, on_event: Callable[[dict], None] | None = None):
        """Run a JSON-capable command. Raise from the callback to request interruption."""
        if not args or "--json" in args:
            raise ValueError("Supply a command without --json")
        env = os.environ.copy()
        if self.home:
            env["LOCALBENCH_HOME"] = str(self.home)
        command = [*self._cli, *map(str, args), "--json"]
        # Never join argv into a shell command. Keep progress and diagnostics separate.
        with tempfile.TemporaryFile("w+", encoding="utf-8") as err, subprocess.Popen(
                command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=err, encoding="utf-8") as proc:
            result = None
            try:
                for line in proc.stdout:
                    if not line.strip():
                        continue
                    result = json.loads(line)
                    if on_event and isinstance(result, dict) and "event" in result:
                        on_event(result)
                code = proc.wait()
            except BaseException:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.communicate(timeout=30)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        proc.communicate()
                raise
            if code:
                err.seek(0)
                details = err.read(65536).strip()
                if details:
                    try:
                        result = json.loads(details.splitlines()[-1])
                    except ValueError:
                        result = {"error": details}
                raise BenchError(code, result if isinstance(result, dict) else {})
            if result is None:
                raise BenchError(code, {"error": "No JSON response"})
            return result

    def run(self, backend: str, models, suites=("performance",), *, preview=False,
            on_event=None, **options) -> dict:
        """Accept CLI option names with underscores, lists for sweeps and booleans for flags."""
        args = ["lab-preview" if preview else "lab", "--backend", backend]
        for flag, items in (("--model", models), ("--suite", suites)):
            values = [items] if isinstance(items, (str, Path)) else list(items)
            if not values:
                raise ValueError(f"{flag} cannot be empty")
            for value in values:
                args.append(f"{flag}={value}")
        for option, value in options.items():
            if not re.fullmatch("[a-z][a-z_0-9]*", option) or option in {"model", "suite", "json", "backend"}:
                raise ValueError("Invalid option")
            if value is None or value is False:
                continue
            flag = "--" + option.replace("_", "-")
            if value is True:
                args.append(flag)
            elif isinstance(value, (tuple, list)) and option in ("peer", "peer_url"):
                args.extend(f"{flag}={item}" for item in value)
            else:
                encoded = ",".join(map(str, value)) if isinstance(value, (list, tuple)) else value
                args.append(f"{flag}={encoded}")
        return self.call(*args, on_event=on_event)

    def history(self, *, archived=False):
        return self.call("lab-history", *(["--all"] if archived else []))

    def report(self, run_id, *, out=None, language="en"):
        return self.call("lab-show", run_id, "--language", language, *(["--out", out] if out else []))

    def resume(self, run_id, *, on_event=None):
        return self.call("lab-resume", run_id, on_event=on_event)

    def compare(self, *runs):
        return self.call("lab-compare", *runs)

    def diagnose(self, run_id, language="en"):
        return self.call("performance-doctor", "--runs", run_id, "--language", language)


class PublicBoard:
    """Read the public v2 snapshot, or point mirror at a downloaded api/v2 directory."""

    base = "https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/"

    def __init__(self, mirror: str | Path | None = None):
        self.mirror = Path(mirror).resolve() if mirror is not None else None

    def _read(self, name: str):
        if self.mirror:
            path = (self.mirror / name).resolve(strict=True)
            if not path.is_relative_to(self.mirror) or not path.is_file():
                raise ValueError("Invalid snapshot path")
            stream = path.open("rb")
        else:
            stream = urllib.request.urlopen(self.base + name, timeout=15)
        with stream:
            body = stream.read(16 * 1024 * 1024 + 1)
        if len(body) > 16 * 1024 * 1024:
            raise ValueError("Snapshot resource exceeds 16 MiB")
        return json.loads(body)

    def catalog(self, section="index"):
        if section not in {"index", "reviews", "stats", "profiles", "comparisons", "filters",
                           "hardware", "models", "rankings", "history"}:
            raise ValueError("Unknown v2 catalog")
        return self._read(section + ".json")

    def detail(self, key: str, *, kind="scores"):
        if kind not in ("scores", "devices", "profiles") or not re.fullmatch("[0-9a-f]{16,64}", key):
            raise ValueError("Invalid detail key")
        return self._read(f"{kind}/{key}.json")

    def entries(self, **criteria):
        index = self.catalog()
        total = index["pages"]
        if index["api_version"] != 2 or type(total) is not int or not 1 <= total <= 10000:
            raise ValueError("Unsupported snapshot")
        seen = set()
        for i in range(1, total + 1):
            page = self._read(f"pages/{i}.json")
            if page["page"] != i or page["pages"] != total or page["total"] != index["total"]:
                raise ValueError("Inconsistent snapshot, refresh and retry")
            for row in page["entries"]:
                if row["id"] in seen:
                    raise ValueError("Duplicate public entry, refresh and retry")
                seen.add(row["id"])
                if all(key in row and row[key] == value for key, value in criteria.items()):
                    yield row
        if len(seen) != index["total"]:
            raise ValueError("Truncated snapshot")
