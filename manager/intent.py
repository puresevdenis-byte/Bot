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
