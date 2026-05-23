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
        local_server_api_key: str = "",
    ) -> None:
        self._platform = platform
        self._store = task_store
        self._local_url = local_server_url.rstrip("/")
        self._local_api_key = local_server_api_key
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
            icon = {
                "pending": "⏳",
                "in_progress": "🔄",
                "done": "✅",
                "failed": "❌",
                "pending_offline": "📵",
            }.get(task.status, "•")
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
        try:
            result = await self._call_local_server(task.title)
        except Exception as e:
            logger.error("EXECUTE_TASK failed for {!r}: {}: {}", task.title, type(e).__name__, e)
            self._store.update(task.id, status="pending_offline", result=str(e))
            await self._platform.send_message(
                chat_id,
                f"📵 Локальный сервер недоступен. Задача *{task.title}* переведена в `pending_offline`.",
            )
            return
        self._store.update(task.id, status="done", result=result[:500] if result else "ok")
        await self._platform.send_message(
            chat_id, f"✅ *{task.title}*\n\n{result[:1000] if result else 'Готово'}"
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
                        "messages": [{"role": "user", "content": incoming.text or ""}],
                    },
                    headers=self._local_headers(),
                )
                resp.raise_for_status()
                text = self._parse_sse(resp.text)
                await self._platform.send_message(incoming.chat_id, text or "...", parse_mode=None)
        except Exception as e:
            logger.error("CLAUDE_FORWARD failed: {}", type(e).__name__)
            await self._platform.send_message(
                incoming.chat_id, "📵 Локальный сервер недоступен."
            )

    # ── Daily check ────────────────────────────────────────────────────────

    async def daily_check(self) -> None:
        """Run full health + task summary and send report to configured chat_id."""
        try:
            health = await self._health_checker.check()

            # Auto-create agent task first (before counting)
            if not health.tunnel_ok:
                existing = self._store.resolve_ref("Восстановить соединение")
                if not existing:
                    self._store.add(
                        title="Восстановить соединение с локальным сервером",
                        priority="high",
                        source="agent",
                    )

            # Snapshot state once, after any auto-creation
            counts: dict[str, int] = {}
            for status in ("pending", "in_progress", "done", "failed", "pending_offline"):
                counts[status] = len(self._store.list(status=status))  # type: ignore

            pending_tasks = self._store.list(status="pending")

            today = datetime.now(timezone.utc).strftime("%-d %B")
            tunnel_icon = "🟢" if health.tunnel_ok else "🔴"
            tunnel_text = "онлайн" if health.tunnel_ok else f"недоступен ({health.error or 'timeout'})"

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
        except Exception as e:
            logger.error("daily_check failed: {}: {}", type(e).__name__, e)

    # ── Internal helpers ───────────────────────────────────────────────────

    def _local_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._local_api_key:
            headers["x-api-key"] = self._local_api_key
        return headers

    @staticmethod
    def _parse_sse(raw: str) -> str:
        """Extract assembled text from an SSE stream (Anthropic format)."""
        import json as _json
        parts: list[str] = []
        for line in raw.splitlines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            try:
                evt = _json.loads(payload)
            except Exception:
                continue
            if evt.get("type") == "content_block_delta":
                delta = evt.get("delta", {})
                if delta.get("type") == "text_delta":
                    parts.append(delta.get("text", ""))
        return "".join(parts)

    async def _call_local_server(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{self._local_url}/v1/messages",
                json={
                    "model": "claude-opus-4-7",
                    "max_tokens": 4096,
                    "messages": [{"role": "user", "content": prompt}],
                },
                headers=self._local_headers(),
            )
            resp.raise_for_status()
            return self._parse_sse(resp.text)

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
