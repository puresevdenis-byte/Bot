# Bot Manager Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a manager agent module (`manager/`) that monitors the free-claude-code bot, persists tasks in `tasks.json`, classifies Telegram messages with DeepSeek, executes subagent work via SSH tunnel to the local server, and runs 24/7 as a standalone process on VPS.

**Architecture:** The manager runs as `python -m manager` — a standalone asyncio process completely separate from the FastAPI server. It starts Telegram polling, registers `ManagerAgent.handle_message` as the message callback, and runs `DailyScheduler` in the background. When the user sends a message, `IntentRouter` classifies it via a single DeepSeek API call; the `ManagerAgent` then handles it directly (task CRUD, health check, report) or forwards it to the local server via reverse SSH tunnel at `http://localhost:18082`.

**Tech Stack:** Python 3.14, python-telegram-bot (already installed), httpx (already installed), pydantic-settings (already installed), asyncio (stdlib), zoneinfo (stdlib)

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `manager/__init__.py` | Modify | Add module docstring only (already exists) |
| `manager/__main__.py` | Create | Standalone entry point for `python -m manager` |
| `manager/tasks.py` | Create | TaskStore — thread-safe CRUD on tasks.json |
| `manager/health.py` | Create | HealthChecker — HTTP ping of tunnel + log age |
| `manager/intent.py` | Create | IntentRouter — DeepSeek single-call classification |
| `manager/scheduler.py` | Create | DailyScheduler — asyncio cron, fires daily_check |
| `manager/agent.py` | Create | ManagerAgent — orchestrates all components |
| `config/settings.py` | Modify | Add 4 manager settings fields |
| `.env` | Modify | Set `MESSAGING_PLATFORM=none` on local Mac |
| `tests/manager/test_tasks.py` | Create | TaskStore unit tests |
| `tests/manager/test_health.py` | Create | HealthChecker unit tests |
| `tests/manager/test_intent.py` | Create | IntentRouter unit tests |
| `tests/manager/test_agent.py` | Create | ManagerAgent unit tests |

---

## Task 1: Settings — add manager config fields

**Files:**
- Modify: `config/settings.py` (find the `# ==================== Messaging Platform Selection ====================` block, add after it)
- Modify: `.env` (local Mac only — disable Telegram polling)

- [ ] **Step 1: Add 4 fields to Settings class**

In `config/settings.py`, find the block that starts with `# ==================== Messaging Platform Selection ====================` (around line 122). Add a new block directly after `messaging_rate_window`:

```python
    # ==================== Manager Agent ====================
    deploy_mode: str = Field(default="local", validation_alias="DEPLOY_MODE")
    local_server_url: str = Field(
        default="http://localhost:8082", validation_alias="LOCAL_SERVER_URL"
    )
    manager_daily_time: str = Field(
        default="09:00", validation_alias="MANAGER_DAILY_TIME"
    )
    manager_tz: str = Field(
        default="Europe/Moscow", validation_alias="MANAGER_TZ"
    )
```

- [ ] **Step 2: Update local .env — disable Telegram polling on Mac**

In `.env`, find `MESSAGING_PLATFORM="none"` — it should already be `none`. Verify:

```sh
grep MESSAGING_PLATFORM /Users/den/free-claude-code/.env
```

Expected output: `MESSAGING_PLATFORM="none"`

If it's not `none`, change it. This prevents two Telegram pollers (local + VPS) conflicting.

- [ ] **Step 3: Verify settings load without errors**

```sh
cd /Users/den/free-claude-code
uv run python -c "from config.settings import get_settings; s = get_settings(); print(s.deploy_mode, s.local_server_url, s.manager_daily_time, s.manager_tz)"
```

Expected output: `local http://localhost:8082 09:00 Europe/Moscow`

- [ ] **Step 4: Commit**

```sh
git add config/settings.py .env
git commit -m "feat(manager): add deploy_mode and manager config settings"
```

---

## Task 2: TaskStore

**Files:**
- Create: `manager/tasks.py`
- Create: `tests/manager/__init__.py`
- Create: `tests/manager/test_tasks.py`

- [ ] **Step 1: Write failing tests**

Create `tests/manager/__init__.py` (empty):
```python
```

Create `tests/manager/test_tasks.py`:
```python
import json
import pytest
from pathlib import Path
from manager.tasks import TaskStore, Task


@pytest.fixture
def store(tmp_path):
    return TaskStore(path=tmp_path / "tasks.json")


def test_add_task_creates_file(store, tmp_path):
    task = store.add(title="Fix bug", priority="high")
    assert (tmp_path / "tasks.json").exists()
    assert task.id
    assert task.title == "Fix bug"
    assert task.status == "pending"
    assert task.priority == "high"
    assert task.source == "user"


def test_list_returns_all(store):
    store.add(title="Task A")
    store.add(title="Task B")
    tasks = store.list()
    assert len(tasks) == 2


def test_list_filter_by_status(store):
    store.add(title="Task A")
    t = store.add(title="Task B")
    store.update(t.id, status="done")
    assert len(store.list(status="pending")) == 1
    assert len(store.list(status="done")) == 1


def test_get_existing(store):
    task = store.add(title="Find me")
    found = store.get(task.id)
    assert found is not None
    assert found.title == "Find me"


def test_get_missing_returns_none(store):
    assert store.get("nonexistent-id") is None


def test_update_status(store):
    task = store.add(title="To update")
    updated = store.update(task.id, status="done", result="All good")
    assert updated is not None
    assert updated.status == "done"
    assert updated.result == "All good"


def test_update_persists(store, tmp_path):
    task = store.add(title="Persistent")
    store.update(task.id, status="in_progress")
    store2 = TaskStore(path=tmp_path / "tasks.json")
    found = store2.get(task.id)
    assert found is not None
    assert found.status == "in_progress"


def test_delete_removes_task(store):
    task = store.add(title="Delete me")
    assert store.delete(task.id) is True
    assert store.get(task.id) is None


def test_delete_missing_returns_false(store):
    assert store.delete("not-here") is False


def test_resolve_ref_by_number(store):
    store.add(title="First")
    store.add(title="Second")
    task = store.resolve_ref("2")
    assert task is not None
    assert task.title == "Second"


def test_resolve_ref_by_partial_title(store):
    store.add(title="Update dependencies")
    task = store.resolve_ref("depend")
    assert task is not None
    assert task.title == "Update dependencies"
```

- [ ] **Step 2: Run tests to verify they fail**

```sh
cd /Users/den/free-claude-code
uv run pytest tests/manager/test_tasks.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'manager.tasks'`

- [ ] **Step 3: Implement TaskStore**

Create `manager/tasks.py`:
```python
"""Persistent task store backed by a JSON file."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

TaskStatus = Literal["pending", "in_progress", "done", "failed", "pending_offline"]
TaskPriority = Literal["low", "medium", "high"]
TaskSource = Literal["user", "agent"]


@dataclass
class Task:
    id: str
    title: str
    status: TaskStatus
    priority: TaskPriority
    source: TaskSource
    created_at: str
    updated_at: str
    description: str | None = None
    due_date: str | None = None
    result: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    """Thread-safe (asyncio single-threaded) CRUD over a tasks.json file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._tasks: dict[str, Task] = {}
        if path.exists():
            self._load()

    def _load(self) -> None:
        data = json.loads(self._path.read_text())
        self._tasks = {d["id"]: Task(**d) for d in data}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps([asdict(t) for t in self._tasks.values()], indent=2)
        )

    def add(
        self,
        title: str,
        description: str | None = None,
        priority: TaskPriority = "medium",
        due_date: str | None = None,
        source: TaskSource = "user",
    ) -> Task:
        now = _now()
        task = Task(
            id=str(uuid.uuid4()),
            title=title,
            description=description,
            status="pending",
            priority=priority,
            due_date=due_date,
            source=source,
            created_at=now,
            updated_at=now,
        )
        self._tasks[task.id] = task
        self._save()
        return task

    def list(self, status: TaskStatus | None = None) -> list[Task]:
        tasks = list(self._tasks.values())
        if status:
            tasks = [t for t in tasks if t.status == status]
        return sorted(tasks, key=lambda t: t.created_at)

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def update(self, task_id: str, **kwargs) -> Task | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        for key, value in kwargs.items():
            if hasattr(task, key):
                setattr(task, key, value)
        task.updated_at = _now()
        self._save()
        return task

    def delete(self, task_id: str) -> bool:
        if task_id not in self._tasks:
            return False
        del self._tasks[task_id]
        self._save()
        return True

    def resolve_ref(self, ref: str) -> Task | None:
        """Resolve a task reference: number (1-based) or partial title match."""
        tasks = self.list()
        if ref.isdigit():
            idx = int(ref) - 1
            return tasks[idx] if 0 <= idx < len(tasks) else None
        ref_lower = ref.lower()
        for task in tasks:
            if ref_lower in task.title.lower():
                return task
        return None
```

- [ ] **Step 4: Run tests to verify they pass**

```sh
uv run pytest tests/manager/test_tasks.py -v
```

Expected: `11 passed`

- [ ] **Step 5: Commit**

```sh
git add manager/tasks.py tests/manager/__init__.py tests/manager/test_tasks.py
git commit -m "feat(manager): add TaskStore with persistent JSON backend"
```

---

## Task 3: HealthChecker

**Files:**
- Create: `manager/health.py`
- Create: `tests/manager/test_health.py`

- [ ] **Step 1: Write failing tests**

Create `tests/manager/test_health.py`:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```sh
uv run pytest tests/manager/test_health.py -v 2>&1 | head -10
```

Expected: `ModuleNotFoundError: No module named 'manager.health'`

- [ ] **Step 3: Implement HealthChecker**

Create `manager/health.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

```sh
uv run pytest tests/manager/test_health.py -v
```

Expected: `5 passed`

- [ ] **Step 5: Commit**

```sh
git add manager/health.py tests/manager/test_health.py
git commit -m "feat(manager): add HealthChecker for tunnel and log monitoring"
```

---

## Task 4: IntentRouter

**Files:**
- Create: `manager/intent.py`
- Create: `tests/manager/test_intent.py`

- [ ] **Step 1: Write failing tests**

Create `tests/manager/test_intent.py`:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```sh
uv run pytest tests/manager/test_intent.py -v 2>&1 | head -10
```

Expected: `ModuleNotFoundError: No module named 'manager.intent'`

- [ ] **Step 3: Implement IntentRouter**

Create `manager/intent.py`:
```python
"""Intent classifier using DeepSeek API."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx
from loguru import logger

DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"

SYSTEM_PROMPT = """\
You are an intent classifier for a Telegram bot manager agent.
Classify the user message into exactly one intent:

- LIST_TASKS: user wants to see the task list (e.g. "покажи задачи", "что запланировано", "список задач")
- ADD_TASK: user wants to add a new task (e.g. "добавь задачу", "нужно сделать", "создай задачу")
- COMPLETE_TASK: user wants to mark a task done (e.g. "задача выполнена", "отметь как готово", "закрой")
- EXECUTE_TASK: user wants a subagent to run a task (e.g. "выполни задачу", "запусти агента")
- HEALTH_CHECK: user wants system health (e.g. "как дела у бота", "всё работает", "статус")
- REPORT: user wants a full daily report (e.g. "/report", "дай отчёт", "полный отчёт")
- CLAUDE_FORWARD: anything else — questions, code requests, general conversation

Respond with JSON only, no markdown fences:
{"intent": "<INTENT>", "params": {}}

For ADD_TASK, include in params: {"title": "...", "priority": "low|medium|high"}
For COMPLETE_TASK and EXECUTE_TASK, include in params: {"ref": "<task number or partial title>"}
"""

VALID_INTENTS = {
    "LIST_TASKS", "ADD_TASK", "COMPLETE_TASK",
    "EXECUTE_TASK", "HEALTH_CHECK", "REPORT", "CLAUDE_FORWARD",
}

FALLBACK = "CLAUDE_FORWARD"


@dataclass
class Intent:
    name: str
    params: dict = field(default_factory=dict)


class IntentRouter:
    """Classifies free-text Telegram messages into structured intents."""

    def __init__(self, deepseek_api_key: str) -> None:
        self._api_key = deepseek_api_key

    async def classify(self, text: str) -> Intent:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    DEEPSEEK_URL,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": DEEPSEEK_MODEL,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": text},
                        ],
                        "temperature": 0,
                        "max_tokens": 128,
                    },
                )
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                intent_name = parsed.get("intent", FALLBACK)
                if intent_name not in VALID_INTENTS:
                    intent_name = FALLBACK
                return Intent(name=intent_name, params=parsed.get("params", {}))
        except Exception as e:
            logger.warning("IntentRouter fallback: {}", type(e).__name__)
            return Intent(name=FALLBACK)
```

- [ ] **Step 4: Run tests to verify they pass**

```sh
uv run pytest tests/manager/test_intent.py -v
```

Expected: `6 passed`

- [ ] **Step 5: Commit**

```sh
git add manager/intent.py tests/manager/test_intent.py
git commit -m "feat(manager): add IntentRouter with DeepSeek classification and CLAUDE_FORWARD fallback"
```

---

## Task 5: DailyScheduler

**Files:**
- Create: `manager/scheduler.py`
- Create: `tests/manager/test_scheduler.py`

- [ ] **Step 1: Write failing tests**

Create `tests/manager/test_scheduler.py`:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```sh
uv run pytest tests/manager/test_scheduler.py -v 2>&1 | head -10
```

Expected: `ModuleNotFoundError: No module named 'manager.scheduler'`

- [ ] **Step 3: Implement DailyScheduler**

Create `manager/scheduler.py`:
```python
"""Daily scheduler that fires ManagerAgent.daily_check at a configured time."""

from __future__ import annotations

import asyncio
from datetime import datetime, time
from typing import TYPE_CHECKING

from loguru import logger

try:
    import zoneinfo
except ImportError:
    from backports import zoneinfo  # type: ignore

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
            target = target.replace(day=target.day + 1)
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
```

- [ ] **Step 4: Run tests to verify they pass**

```sh
uv run pytest tests/manager/test_scheduler.py -v
```

Expected: `4 passed`

- [ ] **Step 5: Commit**

```sh
git add manager/scheduler.py tests/manager/test_scheduler.py
git commit -m "feat(manager): add DailyScheduler with asyncio cron loop"
```

---

## Task 6: ManagerAgent

**Files:**
- Create: `manager/agent.py`
- Create: `tests/manager/test_agent.py`

- [ ] **Step 1: Write failing tests**

Create `tests/manager/test_agent.py`:
```python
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
    assert "пусто" in call_args[0][1].lower() or "нет задач" in call_args[0][1].lower() or "задач" in call_args[0][1].lower()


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
```

- [ ] **Step 2: Run tests to verify they fail**

```sh
uv run pytest tests/manager/test_agent.py -v 2>&1 | head -10
```

Expected: `ModuleNotFoundError: No module named 'manager.agent'`

- [ ] **Step 3: Implement ManagerAgent**

Create `manager/agent.py`:
```python
"""Manager Agent — orchestrates tasks, health checks, and subagent execution."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
from loguru import logger

from manager.health import HealthChecker, HealthStatus
from manager.intent import IntentRouter
from manager.tasks import TaskStore

if TYPE_CHECKING:
    from messaging.models import IncomingMessage
    from messaging.platforms.base import MessagingPlatform


class ManagerAgent:
    """Handles incoming Telegram messages and daily health checks."""

    def __init__(
        self,
        platform: MessagingPlatform,
        task_store: TaskStore,
        local_server_url: str,
        deepseek_api_key: str,
        log_path: Path,
        chat_id: str,
    ) -> None:
        self._platform = platform
        self._store = task_store
        self._local_url = local_server_url.rstrip("/")
        self._chat_id = chat_id
        self._intent_router = IntentRouter(deepseek_api_key=deepseek_api_key)
        self._health_checker = HealthChecker(
            local_server_url=local_server_url, log_path=log_path
        )

    async def handle_message(self, incoming: IncomingMessage) -> None:
        intent = await self._intent_router.classify(incoming.text or "")
        chat_id = incoming.chat_id

        handlers = {
            "LIST_TASKS": self._handle_list_tasks,
            "ADD_TASK": self._handle_add_task,
            "COMPLETE_TASK": self._handle_complete_task,
            "EXECUTE_TASK": self._handle_execute_task,
            "HEALTH_CHECK": self._handle_health_check,
            "REPORT": self._handle_report,
        }

        handler = handlers.get(intent.name)
        if handler:
            await handler(chat_id, intent.params)
        else:
            await self._forward_to_claude(incoming)

    # ── Intent handlers ────────────────────────────────────────────────────

    async def _handle_list_tasks(self, chat_id: str, params: dict) -> None:
        tasks = self._store.list()
        if not tasks:
            await self._platform.send_message(chat_id, "📋 Задач нет. Всё чисто!")
            return
        lines = ["📋 *Список задач:*\n"]
        for i, task in enumerate(tasks, 1):
            icon = {"pending": "⏳", "in_progress": "🔄", "done": "✅", "failed": "❌", "pending_offline": "📵"}.get(task.status, "•")
            lines.append(f"{icon} *{i}.* [{task.priority}] {task.title}")
        await self._platform.send_message(chat_id, "\n".join(lines))

    async def _handle_add_task(self, chat_id: str, params: dict) -> None:
        title = params.get("title", "").strip()
        if not title:
            await self._platform.send_message(chat_id, "❌ Не удалось распознать название задачи.")
            return
        priority = params.get("priority", "medium")
        if priority not in ("low", "medium", "high"):
            priority = "medium"
        task = self._store.add(title=title, priority=priority, source="user")
        await self._platform.send_message(
            chat_id,
            f"✅ Задача добавлена:\n*{task.title}* [{task.priority}]",
        )

    async def _handle_complete_task(self, chat_id: str, params: dict) -> None:
        ref = str(params.get("ref", "")).strip()
        task = self._store.resolve_ref(ref)
        if not task:
            await self._platform.send_message(chat_id, f"❌ Задача не найдена: {ref!r}")
            return
        self._store.update(task.id, status="done")
        await self._platform.send_message(chat_id, f"✅ Выполнено: *{task.title}*")

    async def _handle_execute_task(self, chat_id: str, params: dict) -> None:
        ref = str(params.get("ref", "")).strip()
        task = self._store.resolve_ref(ref)
        if not task:
            await self._platform.send_message(chat_id, f"❌ Задача не найдена: {ref!r}")
            return
        self._store.update(task.id, status="in_progress")
        await self._platform.send_message(chat_id, f"🔄 Запускаю субагента: *{task.title}*")
        try:
            result = await self._call_local_server(task.title)
            self._store.update(task.id, status="done", result=result[:500] if result else "ok")
            await self._platform.send_message(chat_id, f"✅ *{task.title}*\n\n{result[:1000] if result else 'Готово'}")
        except Exception as e:
            self._store.update(task.id, status="pending_offline", result=str(e))
            await self._platform.send_message(
                chat_id,
                f"📵 Локальный сервер недоступен. Задача *{task.title}* переведена в `pending_offline`.",
            )

    async def _handle_health_check(self, chat_id: str, params: dict) -> None:
        status = await self._health_checker.check()
        msg = self._format_health(status)
        await self._platform.send_message(chat_id, msg)

    async def _handle_report(self, chat_id: str, params: dict) -> None:
        await self.daily_check()

    async def _forward_to_claude(self, incoming: IncomingMessage) -> None:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self._local_url}/v1/messages",
                    json={
                        "model": "claude-opus-4-7",
                        "max_tokens": 1024,
                        "messages": [{"role": "user", "content": incoming.text}],
                    },
                    headers={"Content-Type": "application/json"},
                )
                data = resp.json()
                text = data.get("content", [{}])[0].get("text", "")
                await self._platform.send_message(incoming.chat_id, text or "...")
        except Exception as e:
            logger.error("CLAUDE_FORWARD failed: {}", type(e).__name__)
            await self._platform.send_message(
                incoming.chat_id, "📵 Локальный сервер недоступен."
            )

    # ── Daily check ────────────────────────────────────────────────────────

    async def daily_check(self) -> None:
        """Run full health + task summary and send report to configured chat_id."""
        health = await self._health_checker.check()

        counts: dict[str, int] = {}
        for status in ("pending", "in_progress", "done", "failed", "pending_offline"):
            counts[status] = len(self._store.list(status=status))  # type: ignore

        # Auto-create agent task if tunnel is down
        if not health.tunnel_ok:
            existing = self._store.resolve_ref("Восстановить соединение")
            if not existing:
                self._store.add(
                    title="Восстановить соединение с локальным сервером",
                    priority="high",
                    source="agent",
                )

        today = datetime.now(timezone.utc).strftime("%-d %B")
        tunnel_icon = "🟢" if health.tunnel_ok else "🔴"
        tunnel_text = "онлайн" if health.tunnel_ok else f"недоступен ({health.error or 'timeout'})"

        pending_tasks = self._store.list(status="pending")
        task_lines = [f"• [{t.priority}] {t.title}" for t in pending_tasks]

        report = (
            f"📊 *Ежедневный отчёт — {today}*\n\n"
            f"{tunnel_icon} Сервер: {tunnel_text}\n"
            f"📋 Задачи: {counts['done']} выполнено, {counts['pending']} в ожидании, {counts['failed']} ошибок"
        )
        if counts["pending_offline"]:
            report += f", {counts['pending_offline']} оффлайн"

        if task_lines:
            report += "\n\n*Ожидают выполнения:*\n" + "\n".join(task_lines)
        else:
            report += "\n\n✨ Все задачи выполнены!"

        await self._platform.send_message(self._chat_id, report)

    # ── Internal helpers ───────────────────────────────────────────────────

    async def _call_local_server(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{self._local_url}/v1/messages",
                json={
                    "model": "claude-opus-4-7",
                    "max_tokens": 4096,
                    "messages": [{"role": "user", "content": prompt}],
                },
                headers={"Content-Type": "application/json"},
            )
            data = resp.json()
            return data.get("content", [{}])[0].get("text", "")

    @staticmethod
    def _format_health(status: HealthStatus) -> str:
        tunnel = "🟢 онлайн" if status.tunnel_ok else f"🔴 недоступен ({status.error or 'timeout'})"
        if status.log_fresh:
            log = "🟢 свежий"
        elif status.log_age_hours is not None:
            log = f"🟡 устарел ({status.log_age_hours:.1f}ч)"
        else:
            log = "🔴 не найден"
        return f"🏥 *Health Check*\n\nТуннель: {tunnel}\nЛог: {log}"
```

- [ ] **Step 4: Run tests to verify they pass**

```sh
uv run pytest tests/manager/test_agent.py -v
```

Expected: `6 passed`

- [ ] **Step 5: Commit**

```sh
git add manager/agent.py tests/manager/test_agent.py
git commit -m "feat(manager): add ManagerAgent orchestrator with all intent handlers"
```

---

## Task 7: Entry point `__main__.py`

**Files:**
- Create: `manager/__main__.py`

- [ ] **Step 1: Implement standalone entry point**

Create `manager/__main__.py`:
```python
"""Standalone entry point for VPS deployment: python -m manager"""

import asyncio
import os
from pathlib import Path

from loguru import logger

from config.settings import get_settings
from manager.agent import ManagerAgent
from manager.scheduler import DailyScheduler
from manager.tasks import TaskStore
from messaging.platforms.telegram import TelegramPlatform


async def main() -> None:
    settings = get_settings()

    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    if not settings.allowed_telegram_user_id:
        raise RuntimeError("ALLOWED_TELEGRAM_USER_ID is required")

    manager_dir = Path(__file__).parent
    tasks_path = manager_dir / "tasks.json"
    log_path = Path(os.getcwd()) / "server.log"

    task_store = TaskStore(path=tasks_path)

    platform = TelegramPlatform(
        bot_token=settings.telegram_bot_token,
        allowed_user_id=settings.allowed_telegram_user_id,
        voice_note_enabled=False,
        messaging_rate_limit=settings.messaging_rate_limit,
        messaging_rate_window=settings.messaging_rate_window,
    )

    agent = ManagerAgent(
        platform=platform,
        task_store=task_store,
        local_server_url=settings.local_server_url,
        deepseek_api_key=settings.deepseek_api_key,
        log_path=log_path,
        chat_id=settings.allowed_telegram_user_id,
    )

    scheduler = DailyScheduler(
        agent=agent,
        daily_time=settings.manager_daily_time,
        tz=settings.manager_tz,
    )

    platform.on_message(agent.handle_message)

    logger.info("Starting Bot Manager Agent (DEPLOY_MODE={})", settings.deploy_mode)

    await platform.start()
    await scheduler.start()

    logger.info("Bot Manager is running. Press Ctrl+C to stop.")
    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        logger.info("Shutting down Bot Manager...")
        await scheduler.stop()
        await platform.stop()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 2: Verify it can be imported without errors (not started)**

```sh
cd /Users/den/free-claude-code
uv run python -c "import manager.__main__; print('OK')"
```

Expected: `OK`

- [ ] **Step 3: Run all manager tests together**

```sh
uv run pytest tests/manager/ -v
```

Expected: all green, no failures.

- [ ] **Step 4: Commit**

```sh
git add manager/__main__.py
git commit -m "feat(manager): add standalone VPS entry point (python -m manager)"
```

---

## Task 8: VPS deployment

> This task contains shell commands to run on the VPS. No code changes to the repo.

- [ ] **Step 1: SSH into VPS**

```sh
ssh root@5.180.46.38
```

- [ ] **Step 2: Clone repo and set up Python env**

```sh
cd /root
git clone <YOUR_REPO_URL> free-claude-code
cd free-claude-code
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
uv sync
```

- [ ] **Step 3: Create VPS .env**

```sh
cat > /root/free-claude-code/.env << 'EOF'
DEPLOY_MODE=vps
TELEGRAM_BOT_TOKEN=<token from @BotFather>
ALLOWED_TELEGRAM_USER_ID=<your Telegram user ID>
DEEPSEEK_API_KEY=sk-47bc40c72847465dad219cb2a65fa047
LOCAL_SERVER_URL=http://localhost:18082
MANAGER_DAILY_TIME=09:00
MANAGER_TZ=Europe/Moscow
EOF
```

- [ ] **Step 4: Test that manager starts**

```sh
cd /root/free-claude-code
uv run python -m manager
```

Expected: bot sends "🚀 Claude Code Proxy is online!" to your Telegram. Ctrl+C to stop.

- [ ] **Step 5: Install and start systemd service**

```sh
cp /root/free-claude-code/docs/deploy/bot-manager.service /etc/systemd/system/
# Update ExecStart to use uv:
sed -i 's|ExecStart=.*|ExecStart=/root/.local/bin/uv run python -m manager|' /etc/systemd/system/bot-manager.service
systemctl daemon-reload
systemctl enable bot-manager
systemctl start bot-manager
```

- [ ] **Step 6: Verify service is running**

```sh
systemctl status bot-manager
journalctl -u bot-manager -f
```

Expected: service status `active (running)`.

---

## Task 9: autossh tunnel on local Mac

> This task sets up the reverse SSH tunnel so VPS can reach the local server. Run on Mac.

- [ ] **Step 1: Install autossh**

```sh
brew install autossh
```

- [ ] **Step 2: Install LaunchAgent**

```sh
cp /Users/den/free-claude-code/docs/deploy/com.den.autossh-tunnel.plist \
   ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.den.autossh-tunnel.plist
```

- [ ] **Step 3: Verify tunnel is active**

```sh
# On Mac:
cat /tmp/autossh-tunnel.log
# Should show SSH connection established

# On VPS (separate SSH session):
curl -s http://localhost:18082/health
```

Expected: VPS receives a response from the local Mac server.

- [ ] **Step 4: Start local server (if not already running)**

```sh
cd /Users/den/free-claude-code
uv run uvicorn server:app --host 127.0.0.1 --port 8082
```

- [ ] **Step 5: End-to-end test**

Send in Telegram: `как дела у бота?`

Expected: manager responds with health check showing tunnel 🟢 онлайн.

---

## Verification

Run the full test suite to ensure nothing is broken:

```sh
cd /Users/den/free-claude-code
uv run pytest tests/ -v --tb=short
```

Expected: all existing tests pass + new manager tests pass.
