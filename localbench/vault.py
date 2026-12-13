"""Explicit, local history transfer. No model, plug-in, credential or preference files."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

DATABASES = {"lab.sqlite3": "sessions", "history.sqlite3": "runs", "checkups.sqlite3": "reports"}
MAX_BYTES = 16 << 30
MAX_FILES = 10_000
CHUNK = 1024 * 1024


def _allowed(name):
    return name in DATABASES or bool(re.fullmatch(r"reviews/[0-9a-f]{32}\.(jsonl|marks)", name))


def _copy(src, dest, size):
    digest = hashlib.sha256()
    remaining = size
    while remaining > 0:
        block = src.read(min(remaining, CHUNK))
        if not block:
            raise ValueError("Incomplete snapshot")
        digest.update(block)
        dest.write(block)
        remaining -= len(block)
    if src.read(1):
        raise ValueError("Snapshot changed during transfer")
    return digest.hexdigest()


def _check(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables = set()
        for kind, name, sql in db.execute("SELECT type, name, sql FROM sqlite_master"):
            if kind not in ("index", "table") or "virtual table" in (sql or "").lower():
                raise ValueError("Unsupported database objects")
            if kind == "table":
                tables.add(name)
        if (DATABASES[path.name] not in tables or db.execute("PRAGMA quick_check").fetchone() != ("ok",)
                or db.execute("PRAGMA user_version").fetchone()[0] > 1):
            raise ValueError("Damaged or incompatible database")
        # Restoring an old log must never grant permission to clean up an old PID.
        if path.name == "history.sqlite3":
            if not {"attempts", "configs", "resources", "events"} <= tables:
                raise ValueError("Missing history tables")
            if db.execute("SELECT 1 FROM resources WHERE released=0 LIMIT 1").fetchone():
                raise ValueError("Resolve outstanding managed processes before transferring history")


def _files(home, stage):
    for name in DATABASES:
        path = home / name
        if path.is_symlink():
            raise ValueError("Linked databases are not portable")
        if not path.is_file():
            continue
        dest = stage / name
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(dest)) as db:
            src.backup(db)
            db.execute("PRAGMA journal_mode=DELETE")
        _check(dest)
        yield name, dest
    reviews = home / "reviews"
    if reviews.is_symlink():
        raise ValueError("Linked review folder")
    if reviews.is_dir():
        for path in sorted(reviews.iterdir()):
            name = "reviews/" + path.name
            if _allowed(name) and path.is_file() and not path.is_symlink():
                yield name, path


def backup(home, target):
    home = Path(home).resolve()
    target = Path(target).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Choose a new backup file")
    manifest = dict(schema=1, version=__version__, created=datetime.now(timezone.utc).isoformat(), files={})
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp).resolve()
        archive = stage / "snapshot.zip"
        total = 0
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for name, path in _files(home, stage):
                size = path.stat().st_size
                total += size
                if total > MAX_BYTES or len(manifest["files"]) >= MAX_FILES:
                    raise ValueError("History exceeds the portable snapshot limit")
                with path.open("rb") as src, z.open(name, "w", force_zip64=True) as dest:
                    manifest["files"][name] = dict(size=size, sha256=_copy(src, dest, size))
            if not manifest["files"].keys() & DATABASES.keys():
                raise ValueError("No history to back up")
            z.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        archive.chmod(0o600)
        os.link(archive, target)
    return dict(path=str(target), count=len(manifest["files"]), bytes=total, version=__version__)


def restore(archive, destination):
    archive = Path(archive).expanduser().absolute()
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink() or archive.is_symlink() or not archive.is_file():
        raise ValueError("Select a trusted file and a new destination")
    try:
        with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            stage = Path(temp).resolve()
            names = z.namelist()
            if (len(names) > MAX_FILES + 1 or len(set(names)) != len(names)
                    or "manifest.json" not in names or z.getinfo("manifest.json").file_size > (3 << 20)):
                raise ValueError("Invalid backup index")
            manifest = json.loads(z.read("manifest.json"))
            files = manifest.get("files")
            if (manifest.get("schema") != 1 or not isinstance(files, dict)
                    or set(names) != set(files) | {"manifest.json"}
                    or not files.keys() & DATABASES.keys()):
                raise ValueError("Unrecognized LocalBench snapshot")
            total = 0
            for name, record in files.items():
                info = z.getinfo(name)
                total += info.file_size
                if (total > MAX_BYTES or not _allowed(name) or info.file_size != record["size"]
                        or info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)):
                    raise ValueError("Unsupported snapshot entry")
            if total > shutil.disk_usage(stage).free:
                raise ValueError("Not enough free space to restore history")
            for name, record in files.items():
                path = stage / name
                path.parent.mkdir(mode=0o700, exist_ok=True)
                with z.open(name) as src, path.open("xb") as dest:
                    digest = _copy(src, dest, record["size"])
                if digest != record["sha256"]:
                    raise ValueError("Backup integrity check failed")
                path.chmod(0o600)
                if name in DATABASES:
                    _check(path)
            # Verify all entries before making anything visible in the chosen folder.
            if destination.exists() or destination.is_symlink():
                raise ValueError("Restore destination is in use")
            stage.rename(destination)
    except (zipfile.BadZipFile, AttributeError, KeyError, RecursionError, TypeError, EOFError) as exc:
        raise ValueError("Invalid LocalBench backup") from exc
    return dict(path=str(destination), count=len(files), bytes=total, version=manifest.get("version"))
