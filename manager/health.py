"""Health checker for the local server and log freshness."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx


@dataclass
class HealthStatus:
    tunnel_ok: bool
    log_fresh: bool
    log_age_hours: float | None = None
    error: str | None = None


class HealthChecker:
    """Checks tunnel reachability and server log freshness."""

    STALE_HOURS = 24.0

    def __init__(self, local_server_url: str, log_path: Path) -> None:
        self._url = local_server_url.rstrip("/") + "/health"
        self._log_path = log_path

    async def check(self) -> HealthStatus:
        tunnel_ok, error = await self._check_tunnel()
        log_fresh, log_age_hours = self._check_log()
        return HealthStatus(
            tunnel_ok=tunnel_ok,
            log_fresh=log_fresh,
            log_age_hours=log_age_hours,
            error=error,
        )

    async def _check_tunnel(self) -> tuple[bool, str | None]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(self._url)
                return resp.status_code < 500, None
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def _check_log(self) -> tuple[bool, float | None]:
        if not self._log_path.exists():
            return False, None
        try:
            last_line = self._last_nonempty_line(self._log_path)
            if not last_line:
                return False, None
            data = json.loads(last_line)
            ts_str = data.get("time", "")
            ts = datetime.fromisoformat(ts_str)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
            return age_hours < self.STALE_HOURS, age_hours
        except Exception:
            return False, None

    @staticmethod
    def _last_nonempty_line(path: Path) -> str:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            if size == 0:
                return ""
            pos = size - 1
            while pos >= 0:
                f.seek(pos)
                char = f.read(1)
                if char == b"\n" and pos < size - 1:
                    return f.read().decode("utf-8", errors="replace").strip()
                pos -= 1
            f.seek(0)
            return f.read().decode("utf-8", errors="replace").strip()
