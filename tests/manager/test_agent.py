import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from manager.agent import ManagerAgent
from manager.tasks import TaskStore
from manager.health import HealthStatus
from messaging.models import IncomingMessage


def make_incoming(text: str, chat_id: str = "123") -> IncomingMessage:
    return IncomingMessage(
        text=text,
        chat_id=chat_id,
        user_id="456",
        message_id="1",
        platform="telegram",
    )


@pytest.fixture
def platform():
    p = MagicMock()
    p.send_message = AsyncMock(return_value="999")
    p.queue_send_message = AsyncMock(return_value="999")
    return p


@pytest.fixture
def task_store(tmp_path):
    return TaskStore(path=tmp_path / "tasks.json")


@pytest.fixture
def agent(platform, task_store):
    return ManagerAgent(
        platform=platform,
        task_store=task_store,
        local_server_url="http://localhost:18082",
        deepseek_api_key="test-key",
        log_path=Path("/tmp/fake.log"),
        chat_id="123",
    )


@pytest.mark.asyncio
async def test_handle_list_tasks_empty(agent, platform):
    from manager.intent import Intent
    with patch.object(agent._intent_router, "classify", AsyncMock(return_value=Intent("LIST_TASKS"))):
        await agent.handle_message(make_incoming("покажи задачи"))
    platform.send_message.assert_awaited_once()
    call_args = platform.send_message.call_args
    assert "задач" in call_args[0][1].lower()


@pytest.mark.asyncio
async def test_handle_add_task(agent, platform, task_store):
    from manager.intent import Intent
    intent = Intent("ADD_TASK", {"title": "Fix login bug", "priority": "high"})
    with patch.object(agent._intent_router, "classify", AsyncMock(return_value=intent)):
        await agent.handle_message(make_incoming("добавь задачу: Fix login bug"))
    tasks = task_store.list()
    assert len(tasks) == 1
    assert tasks[0].title == "Fix login bug"
    assert tasks[0].priority == "high"
    platform.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_handle_complete_task(agent, platform, task_store):
    from manager.intent import Intent
    task_store.add(title="Fix login bug")
    intent = Intent("COMPLETE_TASK", {"ref": "1"})
    with patch.object(agent._intent_router, "classify", AsyncMock(return_value=intent)):
        await agent.handle_message(make_incoming("задача 1 выполнена"))
    assert task_store.list(status="done")[0].title == "Fix login bug"


@pytest.mark.asyncio
async def test_handle_health_check(agent, platform):
    from manager.intent import Intent
    health = HealthStatus(tunnel_ok=True, log_fresh=True)
    with patch.object(agent._intent_router, "classify", AsyncMock(return_value=Intent("HEALTH_CHECK"))):
        with patch.object(agent._health_checker, "check", AsyncMock(return_value=health)):
            await agent.handle_message(make_incoming("как дела?"))
    platform.send_message.assert_awaited_once()
    msg = platform.send_message.call_args[0][1]
    assert "онлайн" in msg.lower() or "ok" in msg.lower() or "работает" in msg.lower()


@pytest.mark.asyncio
async def test_daily_check_sends_report(agent, platform, task_store):
    task_store.add(title="Task A")
    task_store.add(title="Task B")
    health = HealthStatus(tunnel_ok=True, log_fresh=True)
    with patch.object(agent._health_checker, "check", AsyncMock(return_value=health)):
        await agent.daily_check()
    platform.send_message.assert_awaited_once()
    msg = platform.send_message.call_args[0][1]
    assert "отчёт" in msg.lower() or "задач" in msg.lower()


@pytest.mark.asyncio
async def test_execute_task_offline_when_tunnel_down(agent, platform, task_store):
    from manager.intent import Intent
    task = task_store.add(title="Run analysis")
    intent = Intent("EXECUTE_TASK", {"ref": "1"})
    with patch.object(agent._intent_router, "classify", AsyncMock(return_value=intent)):
        with patch.object(agent, "_call_local_server", AsyncMock(side_effect=Exception("connection refused"))):
            await agent.handle_message(make_incoming("выполни задачу 1"))
    updated = task_store.get(task.id)
    assert updated.status == "pending_offline"
