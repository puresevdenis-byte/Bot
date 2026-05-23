import pytest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock

from manager.health import HealthChecker, HealthStatus


@pytest.fixture
def log_file(tmp_path):
    log = tmp_path / "server.log"
    log.write_text('{"time": "2026-05-23T09:00:00", "level": "INFO", "message": "ok"}')
    return log


@pytest.fixture
def checker(log_file):
    return HealthChecker(
        local_server_url="http://localhost:18082",
        log_path=log_file,
    )


@pytest.mark.asyncio
async def test_tunnel_ok_when_server_responds(checker):
    mock_response = MagicMock()
    mock_response.status_code = 200

    with patch("httpx.AsyncClient.get", AsyncMock(return_value=mock_response)):
        status = await checker.check()

    assert status.tunnel_ok is True
    assert status.error is None


@pytest.mark.asyncio
async def test_tunnel_fail_on_connection_error(checker):
    import httpx

    with patch("httpx.AsyncClient.get", AsyncMock(side_effect=httpx.ConnectError("refused"))):
        status = await checker.check()

    assert status.tunnel_ok is False
    assert status.error is not None


@pytest.mark.asyncio
async def test_log_fresh_when_recent(checker, log_file):
    recent_ts = datetime.now(timezone.utc).isoformat()
    log_file.write_text(f'{{"time": "{recent_ts}", "level": "INFO", "message": "ok"}}')

    with patch("httpx.AsyncClient.get", AsyncMock(return_value=MagicMock(status_code=200))):
        status = await checker.check()

    assert status.log_fresh is True


@pytest.mark.asyncio
async def test_log_stale_when_old(checker, log_file):
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    log_file.write_text(f'{{"time": "{old_ts}", "level": "INFO", "message": "ok"}}')

    with patch("httpx.AsyncClient.get", AsyncMock(return_value=MagicMock(status_code=200))):
        status = await checker.check()

    assert status.log_fresh is False
    assert status.log_age_hours is not None
    assert status.log_age_hours > 24


@pytest.mark.asyncio
async def test_log_missing_sets_log_fresh_false(tmp_path):
    checker = HealthChecker(
        local_server_url="http://localhost:18082",
        log_path=tmp_path / "missing.log",
    )
    with patch("httpx.AsyncClient.get", AsyncMock(return_value=MagicMock(status_code=200))):
        status = await checker.check()

    assert status.log_fresh is False
