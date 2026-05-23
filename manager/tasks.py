"""Persistent task store backed by a JSON file."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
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
        try:
            data = json.loads(self._path.read_text())
            self._tasks = {d["id"]: Task(**d) for d in data}
        except (json.JSONDecodeError, KeyError, TypeError):
            self._tasks = {}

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

    _IMMUTABLE_FIELDS = frozenset({"id", "created_at"})

    def update(self, task_id: str, **kwargs) -> Task | None:
        task = self._tasks.get(task_id)
        if task is None:
            return None
        for key, value in kwargs.items():
            if key not in self._IMMUTABLE_FIELDS and hasattr(task, key):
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
