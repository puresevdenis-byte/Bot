"""Daily scheduler that fires ManagerAgent.daily_check at a configured time."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from loguru import logger

import zoneinfo

if TYPE_CHECKING:
    from manager.agent import ManagerAgent


class DailyScheduler:
    """Fires agent.daily_check() every day at a configured wall-clock time."""

    def __init__(self, agent: ManagerAgent, daily_time: str, tz: str) -> None:
        self._agent = agent
        hour, minute = (int(x) for x in daily_time.split(":"))
        self._target_time = time(hour=hour, minute=minute)
        try:
            self._tz = zoneinfo.ZoneInfo(tz)
        except Exception:
            self._tz = zoneinfo.ZoneInfo("UTC")
        self._task: asyncio.Task | None = None

    def _seconds_until_next_run(self) -> float:
        now = datetime.now(self._tz)
        target = now.replace(
            hour=self._target_time.hour,
            minute=self._target_time.minute,
            second=0,
            microsecond=0,
        )
        if target <= now:
            target = target + timedelta(days=1)
        return (target - now).total_seconds()

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop())
        logger.info(
            "DailyScheduler started, next run in {:.0f}s",
            self._seconds_until_next_run(),
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("DailyScheduler stopped")

    async def run_now(self) -> None:
        """Trigger daily_check immediately (used for /report command)."""
        await self._agent.daily_check()

    async def _loop(self) -> None:
        while True:
            delay = self._seconds_until_next_run()
            logger.debug("DailyScheduler sleeping {:.0f}s until next run", delay)
            await asyncio.sleep(delay)
            try:
                await self._agent.daily_check()
            except Exception as e:
                logger.error("DailyScheduler: daily_check failed: {}", type(e).__name__)
