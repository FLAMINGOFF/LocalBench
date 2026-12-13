"""One-shot windows use absolute instants, including through repeated local hours."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from zoneinfo import ZoneInfo


def instant(value: str, zone: str) -> float:
    tz = ZoneInfo(zone)
    wall = datetime.fromisoformat(value)
    if wall.tzinfo is None:
        wall = wall.replace(tzinfo=tz, fold=0)
    when = wall.timestamp()
    local = datetime.fromtimestamp(when, tz)
    if (local.replace(tzinfo=None) != wall.replace(tzinfo=None)
            or local.utcoffset() != wall.utcoffset()):
        raise ValueError("窗口时刻不存在，或 UTC 偏移与所选时区不符")
    return when


@dataclass(frozen=True)
class Window:
    zone: str
    start: float
    end: float
    id: str

    @classmethod
    def parse(cls, zone, start, end, plan_id):
        begin, finish = instant(start, zone), instant(end, zone)
        if begin >= finish:
            raise ValueError("结束时间必须晚于开始时间")
        key = sha256(f"{plan_id}:{begin}:{finish}".encode()).hexdigest()
        return cls(zone, begin, finish, key)

    def snapshot(self):
        return asdict(self)

    def fits(self, now: float, upper_seconds: float) -> bool:
        return self.start <= now < self.end and now + upper_seconds <= self.end

    def timeout(self, now: float, limit: float) -> float:
        return min(limit, max(0.0, self.end + 60 - now))
