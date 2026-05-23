import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from manager.scheduler import DailyScheduler


@pytest.fixture
def mock_agent():
    agent = MagicMock()
    agent.daily_check = AsyncMock()
    return agent


@pytest.fixture
def scheduler(mock_agent):
    return DailyScheduler(agent=mock_agent, daily_time="09:00", tz="Europe/Moscow")


def test_seconds_until_next_run_positive(scheduler):
    secs = scheduler._seconds_until_next_run()
    assert 0 < secs <= 86400


@pytest.mark.asyncio
async def test_stop_before_start_is_noop(scheduler):
    await scheduler.stop()  # should not raise


@pytest.mark.asyncio
async def test_start_and_stop(scheduler):
    await scheduler.start()
    assert scheduler._task is not None
    await scheduler.stop()
    assert scheduler._task is None or scheduler._task.done()


@pytest.mark.asyncio
async def test_run_now_calls_daily_check(scheduler, mock_agent):
    await scheduler.run_now()
    mock_agent.daily_check.assert_awaited_once()
