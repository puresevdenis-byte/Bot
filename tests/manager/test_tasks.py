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
