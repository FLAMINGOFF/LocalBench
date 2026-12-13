"""Transactional public issue index. No GitHub bodies, account names or credentials persist."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import community as wire

FILENAME = "community-public.sqlite3"


def _timestamp(value):
    if not wire._published(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _record(issue):
    """Validate both envelope and signed contents. Ignore unrelated GitHub issues."""
    title, body = issue.get("title"), issue.get("body")
    if not isinstance(title, str):
        return None
    version = next(
        (v for v in (1, 2, 3) if title.startswith(wire._TITLE.format(v))), None
    )
    if version is None:
        return None
    if not isinstance(body, str) or len(body) > 2048:
        raise ValueError
    match = re.fullmatch(
        wire._BODY.format(version, "([^\n]+)"), body.replace("\r\n", "\n").strip()
    )
    entry = wire._parse(match[1]) if match else None
    if (
        not wire._valid(entry)
        or entry["v"] != version
        or title != wire._TITLE.format(version) + entry["id"][:12]
    ):
        raise ValueError
    return entry


def _rows(db):
    data = []
    for number, stamp, raw in db.execute(
        "SELECT issue, published, payload FROM issues ORDER BY issue DESC"
    ):
        entry = wire._parse(raw)
        if not (
            wire._integer(number, 1, 2**31)
            and wire._valid(entry)
            and (stamp is None or _timestamp(stamp))
        ):
            raise ValueError("公开成绩缓存校验失败")
        data.append({"entry": entry, "issue": number, "published": stamp})
    return data


def _refresh(db, force):
    now = datetime.now(UTC)
    state = db.execute("SELECT cursor, reconciled FROM state WHERE id=1").fetchone()
    cursor = _timestamp(state[0]) if state else None
    previous = _timestamp(state[1]) if state else None
    full = (
        force
        or not cursor
        or not previous
        or not timedelta(0) <= now - previous < timedelta(days=1)
    )
    if full:
        db.execute("DELETE FROM issues")
        previous = now
        cursor = None
    since = (
        cursor.isoformat(timespec="seconds").replace("+00:00", "Z") if cursor else None
    )
    latest = None
    rejected = 0
    page = 1
    seen = set()
    while True:
        items = wire._page(page, since=since) if since else wire._page(page)
        if len(items) == wire._PAGE_SIZE:
            fingerprint = wire._digest(
                [
                    item.get("number") if isinstance(item, dict) else None
                    for item in items
                ]
            )
            if fingerprint in seen:
                raise RuntimeError("GitHub 返回重复页面，已保留上次快照")
            seen.add(fingerprint)
        for issue in items:
            if not isinstance(issue, dict):
                continue
            updated = _timestamp(issue.get("updated_at"))
            if updated and (not latest or updated > latest):
                latest = updated
            number = issue.get("number")
            if not wire._integer(number, 1, 2**31) or "pull_request" in issue:
                continue
            # An edit may turn a once valid score into a different issue or invalid data.
            db.execute("DELETE FROM issues WHERE issue=?", (number,))
            if issue.get("state") != "open":
                continue
            try:
                entry = _record(issue)
            except (ValueError, TypeError, OverflowError):
                rejected += 1
                continue
            if entry is None:
                continue
            stamp = issue.get("created_at")
            db.execute(
                "INSERT INTO issues VALUES (?,?,?)",
                (number, stamp if _timestamp(stamp) else None, wire._json(entry)),
            )
        if len(items) < wire._PAGE_SIZE:
            break
        page += 1
    # GitHub's since bound is exclusive. Overlap a minute to catch equal-second
    # changes and avoid skipping edits submitted while the pages were read.
    if latest:
        cursor = min(now, latest) - timedelta(minutes=1)

    def iso(value):
        return (
            value.isoformat(timespec="seconds").replace("+00:00", "Z")
            if value
            else None
        )

    db.execute(
        "INSERT OR REPLACE INTO state VALUES (1,?,?)", (iso(cursor), iso(previous))
    )
    data = _rows(db)
    db.execute(
        "INSERT INTO history VALUES (?,?,?,?,?)",
        (iso(now), int(full), page, len(data), rejected),
    )
    return data, {
        "full": bool(full),
        "pages": page,
        "rejected": rejected,
        "since": since,
    }


def records(home: Path, *, sync=False, full=False):
    path = home / FILENAME
    if not path.exists() and not sync:
        return None, {}
    try:
        with closing(sqlite3.connect(path, timeout=20)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if not sync:
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='issues'"
                ).fetchone():
                    return None, {}
                return _rows(db), {}
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS issues(issue INTEGER PRIMARY KEY, published TEXT, payload TEXT NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, cursor TEXT, reconciled TEXT)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS history(synced TEXT, full INTEGER, pages INTEGER, active INTEGER, rejected INTEGER)"
                )
                return _refresh(db, full)
    except sqlite3.Error as exc:
        raise ValueError("无法读取或写入公开成绩缓存") from exc
