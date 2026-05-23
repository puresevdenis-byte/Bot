import json
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from manager.intent import IntentRouter, Intent


def _mock_response(intent: str, params: dict = None):
    content = json.dumps({"intent": intent, "params": params or {}})
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": content}}]
    }
    return mock_resp


@pytest.fixture
def router():
    return IntentRouter(deepseek_api_key="test-key")


@pytest.mark.asyncio
async def test_classify_list_tasks(router):
    with patch("httpx.AsyncClient.post", AsyncMock(return_value=_mock_response("LIST_TASKS"))):
        intent = await router.classify("покажи задачи")
    assert intent.name == "LIST_TASKS"
    assert intent.params == {}


@pytest.mark.asyncio
async def test_classify_add_task(router):
    params = {"title": "Обновить зависимости", "priority": "high"}
    with patch("httpx.AsyncClient.post", AsyncMock(return_value=_mock_response("ADD_TASK", params))):
        intent = await router.classify("добавь задачу высокого приоритета: обновить зависимости")
    assert intent.name == "ADD_TASK"
    assert intent.params["title"] == "Обновить зависимости"
    assert intent.params["priority"] == "high"


@pytest.mark.asyncio
async def test_classify_execute_task(router):
    params = {"ref": "1"}
    with patch("httpx.AsyncClient.post", AsyncMock(return_value=_mock_response("EXECUTE_TASK", params))):
        intent = await router.classify("выполни первую задачу")
    assert intent.name == "EXECUTE_TASK"


@pytest.mark.asyncio
async def test_fallback_on_api_error(router):
    import httpx
    with patch("httpx.AsyncClient.post", AsyncMock(side_effect=httpx.ConnectError("fail"))):
        intent = await router.classify("любое сообщение")
    assert intent.name == "CLAUDE_FORWARD"


@pytest.mark.asyncio
async def test_fallback_on_bad_json(router):
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "not json at all"}}]
    }
    with patch("httpx.AsyncClient.post", AsyncMock(return_value=mock_resp)):
        intent = await router.classify("что-то")
    assert intent.name == "CLAUDE_FORWARD"


@pytest.mark.asyncio
async def test_classify_report(router):
    with patch("httpx.AsyncClient.post", AsyncMock(return_value=_mock_response("REPORT"))):
        intent = await router.classify("/report")
    assert intent.name == "REPORT"
