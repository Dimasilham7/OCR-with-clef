"""Daily CV quota (default 40 CVs per day), shared by every process on the host.

The count lives in a small JSON file guarded by an OS file lock, so the API (any number
of uvicorn workers) and the MCP server draw from the same 40. A slot is reserved before
any model call and handed back if the request fails, so only delivered results count.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

try:  # Unix
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt


class CvQuotaExceeded(Exception):
    def __init__(self, status: dict[str, Any]) -> None:
        self.status = status
        super().__init__(
            f"Daily CV limit reached ({status['used']}/{status['limit']}). "
            f"Resets at {status['resets_at']}."
        )

    def detail(self) -> dict[str, Any]:
        return {"code": "cv_daily_limit", "message": str(self), **self.status}


class CvQuota:
    def __init__(self, path: Path, limit: int, utc_offset_hours: float = 7.0) -> None:
        self.path = Path(path)
        self.limit = int(limit)
        self.tz = timezone(timedelta(hours=utc_offset_hours))
        self._thread_lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.limit > 0

    def _now(self) -> datetime:
        return datetime.now(self.tz)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        with self._thread_lock, open(lock_path, "a+b") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            else:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)  # retries ~10s, then raises
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(fh, fcntl.LOCK_UN)
                else:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)

    def _read(self, day: str) -> int:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        if not isinstance(data, dict) or data.get("day") != day:
            return 0  # new day -> counter resets
        return max(0, int(data.get("used") or 0))

    def _write(self, day: str, used: int) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({"day": day, "used": used}), encoding="utf-8")
        os.replace(tmp, self.path)

    def _status(self, day: str, used: int) -> dict[str, Any]:
        now = self._now()
        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return {
            "day": day,
            "used": used,
            "limit": self.limit if self.enabled else None,
            "remaining": max(0, self.limit - used) if self.enabled else None,
            "resets_at": tomorrow.isoformat(),
            "retry_after_s": int((tomorrow - now).total_seconds()) + 1,
        }

    def status(self) -> dict[str, Any]:
        day = self._now().date().isoformat()
        with self._locked():
            return self._status(day, self._read(day))

    def reserve(self) -> str:
        """Take one CV slot for today, or raise CvQuotaExceeded. Returns the day key."""
        day = self._now().date().isoformat()
        with self._locked():
            used = self._read(day)
            if self.enabled and used >= self.limit:
                raise CvQuotaExceeded(self._status(day, used))
            self._write(day, used + 1)
        return day

    def release(self, day: str) -> None:
        """Give a slot back (the request failed). No-op once the day rolled over."""
        with self._locked():
            used = self._read(day)
            if used > 0:
                self._write(day, used - 1)

    @contextmanager
    def slot(self) -> Iterator[None]:
        day = self.reserve()
        try:
            yield
        except BaseException:
            self.release(day)
            raise
