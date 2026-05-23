# Bot Manager Agent

Автономный агент для управления `free-claude-code` ботом через Telegram.
Живёт на VPS, работает 24/7 даже когда локальный Mac выключен.

---

## Что делает

- **Принимает команды на свободном языке** через Telegram: "добавь задачу", "покажи что запланировано", "выполни вторую задачу"
- **Ежедневно в 09:00** шлёт отчёт: здоровье сервера + прогресс задач
- **Делегирует работу** субагентам через локальный сервер (Claude CLI + DeepSeek)
- **Работает офлайн**: задачи ставятся в очередь, выполняются когда Mac вернётся

---

## Структура

```
manager/
├── __init__.py        # Точка входа модуля
├── agent.py           # ManagerAgent — главный оркестратор
├── tasks.py           # TaskStore — CRUD для tasks.json
├── scheduler.py       # DailyScheduler — ежедневный cron на asyncio
├── health.py          # HealthChecker — проверка туннеля и логов
├── intent.py          # IntentRouter — классификация через DeepSeek API
├── tasks.json         # Хранилище задач (не коммитить после первого запуска)
└── README.md          # Этот файл
```

---

## Схема работы

```
Telegram
   │
   ▼
IntentRouter  ──(DeepSeek API)──►  классифицирует сообщение
   │
   ├── LIST_TASKS    ──► TaskStore.list()  ──► Telegram ответ
   ├── ADD_TASK      ──► TaskStore.add()   ──► Telegram ответ
   ├── COMPLETE_TASK ──► TaskStore.update() ─► Telegram ответ
   ├── HEALTH_CHECK  ──► HealthChecker     ──► Telegram ответ
   ├── REPORT        ──► daily_check()     ──► Telegram ответ
   │
   ├── EXECUTE_TASK  ──► HTTP → localhost:18082 (reverse SSH tunnel)
   │                          └──► локальный free-claude-code
   │                                └──► Claude CLI → DeepSeek
   │                                      └──► результат → Telegram
   │
   └── CLAUDE_FORWARD ─► ClaudeMessageHandler (обычный запрос к Claude)
```

---

## Схема задачи (tasks.json)

```json
{
  "id": "uuid4",
  "title": "Краткое название",
  "description": "Полное описание или null",
  "status": "pending | in_progress | done | failed | pending_offline",
  "priority": "low | medium | high",
  "due_date": "2026-05-25T09:00:00+03:00 | null",
  "source": "user | agent",
  "created_at": "ISO datetime",
  "updated_at": "ISO datetime",
  "result": "Текст результата или null"
}
```

**Статусы:**
- `pending` — ждёт выполнения
- `in_progress` — выполняется субагентом
- `done` — завершено успешно
- `failed` — ошибка, см. поле `result`
- `pending_offline` — локальный сервер недоступен, задача в очереди

---

## Настройка

### VPS

1. Клонировать репозиторий:
   ```sh
   git clone <repo> /root/free-claude-code
   cd /root/free-claude-code
   uv sync
   ```

2. Создать `.env` (только для VPS):
   ```env
   DEPLOY_MODE=vps
   TELEGRAM_BOT_TOKEN=<токен от @BotFather>
   ALLOWED_TELEGRAM_USER_ID=<твой Telegram user ID>
   DEEPSEEK_API_KEY=<ключ DeepSeek>
   LOCAL_SERVER_URL=http://localhost:18082
   MANAGER_DAILY_TIME=09:00
   MANAGER_TZ=Europe/Moscow
   ```

3. Установить systemd сервис:
   ```sh
   cp docs/deploy/bot-manager.service /etc/systemd/system/
   systemctl enable bot-manager
   systemctl start bot-manager
   ```

4. Проверить:
   ```sh
   systemctl status bot-manager
   journalctl -u bot-manager -f
   ```

### Локальный Mac

1. В `.env` добавить:
   ```env
   MESSAGING_PLATFORM=none
   ```

2. Установить `autossh`:
   ```sh
   brew install autossh
   ```

3. Установить LaunchAgent для reverse-туннеля:
   ```sh
   cp docs/deploy/com.den.autossh-tunnel.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.den.autossh-tunnel.plist
   ```
   Туннель поднимается автоматически при входе и после сна/смены сети.

---

## Обновление

```sh
# На VPS:
cd /root/free-claude-code
git pull
systemctl restart bot-manager
```

---

## Примеры команд в Telegram

```
покажи все задачи
добавь задачу высокого приоритета: обновить зависимости
выполни первую задачу
отметь задачу 3 как выполненную
как дела у бота?
дай полный отчёт
```

---

## Ежедневный отчёт (пример)

```
📊 Ежедневный отчёт — 23 мая

🟢 Сервер: онлайн
📋 Задачи: 2 выполнено, 3 в ожидании, 0 ошибок

Ожидают выполнения:
• [high] Добавить эндпоинт /metrics
• [medium] Обновить README
• [low] Проверить зависимости

Следующая проверка: завтра в 09:00
```

---

## Дизайн-документ

Полная спецификация: [docs/superpowers/specs/2026-05-23-bot-manager-design.md](../docs/superpowers/specs/2026-05-23-bot-manager-design.md)
