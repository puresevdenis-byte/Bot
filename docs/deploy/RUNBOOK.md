# Bot Manager — Runbook

Инструкция по полному восстановлению системы с нуля.

---

## Архитектура

```
Telegram ──► VPS (89.127.196.174) ──► ManagerAgent
                                           │
                          reverse SSH tunnel (port 18082)
                                           │
                                      Mac :8082
                                  free-claude-code
                                  (Claude CLI + DeepSeek)
```

- **VPS** — принимает Telegram сообщения, управляет задачами, отправляет ежедневный отчёт
- **Mac** — запускает free-claude-code сервер (порт 8082) для выполнения Claude-задач
- **Туннель** — autossh на Mac создаёт reverse tunnel: VPS:18082 → Mac:8082

---

## Ключевые данные

| Параметр | Значение |
|---|---|
| VPS IP | 89.127.196.174 |
| VPS пользователь | root |
| Репозиторий | https://github.com/puresevdenis-byte/Bot.git |
| Ветка | feat/bot-manager-agent |
| Порт локального сервера | 8082 |
| Порт туннеля на VPS | 18082 |
| Telegram user ID | 8401034274 |
| Ежедневный отчёт | 09:00 MSK |

---

## Восстановление VPS

### 1. SSH доступ

```sh
# Добавить SSH ключ (если новый сервер)
ssh-copy-id -i ~/.ssh/id_rsa.pub root@89.127.196.174

# Проверить подключение
ssh root@89.127.196.174 "echo OK"
```

### 2. Клонировать репо и установить зависимости

```sh
ssh root@89.127.196.174

cd /root
git clone https://github.com/puresevdenis-byte/Bot.git free-claude-code
cd free-claude-code
git checkout feat/bot-manager-agent

curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
uv sync
```

### 3. Создать .env

```sh
# Скопировать шаблон
cp /root/free-claude-code/docs/deploy/.env.vps.example /root/free-claude-code/.env

# Заполнить секреты (нужны: TELEGRAM_BOT_TOKEN, ALLOWED_TELEGRAM_USER_ID, DEEPSEEK_API_KEY, LOCAL_SERVER_API_KEY)
nano /root/free-claude-code/.env
```

Текущие значения (хранятся в 1Password / локальном Mac .env):
- `TELEGRAM_BOT_TOKEN` — от @BotFather
- `ALLOWED_TELEGRAM_USER_ID` — 8401034274
- `DEEPSEEK_API_KEY` — в `~/.env` на Mac
- `LOCAL_SERVER_API_KEY` — значение `ANTHROPIC_AUTH_TOKEN` из Mac `.env` (сейчас: `freecc`)

### 4. Установить systemd сервис

```sh
cp /root/free-claude-code/docs/deploy/bot-manager.service /etc/systemd/system/
sed -i 's|ExecStart=.*|ExecStart=/root/.local/bin/uv run python -m manager|' /etc/systemd/system/bot-manager.service
systemctl daemon-reload
systemctl enable bot-manager
systemctl start bot-manager
```

### 5. Проверить

```sh
systemctl status bot-manager
journalctl -u bot-manager -f
```

---

## Обновление кода на VPS

```sh
ssh root@89.127.196.174
cd /root/free-claude-code
git pull
systemctl restart bot-manager
journalctl -u bot-manager -f
```

---

## Восстановление Mac (reverse SSH туннель)

### Предусловия

- autossh установлен: `brew install autossh`
- SSH ключ добавлен на VPS: `ssh-copy-id -i ~/.ssh/id_rsa.pub root@89.127.196.174`

### Установить LaunchAgent

```sh
cp /Users/den/free-claude-code/docs/deploy/com.den.autossh-tunnel.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.den.autossh-tunnel.plist
```

### Проверить туннель

```sh
# На Mac — процесс должен быть активен
launchctl list | grep autossh

# На VPS — порт 18082 должен слушать
ssh root@89.127.196.174 "ss -tlnp | grep 18082"

# Сквозная проверка туннеля
ssh root@89.127.196.174 "curl -s http://localhost:18082/health"
# Ожидается: {"status":"healthy"}
```

### Перезапустить туннель

```sh
launchctl unload ~/Library/LaunchAgents/com.den.autossh-tunnel.plist
launchctl load ~/Library/LaunchAgents/com.den.autossh-tunnel.plist
```

---

## Mac: локальный free-claude-code сервер

```sh
# Запустить сервер (если не запущен)
cd /Users/den/free-claude-code
uv run python -m uvicorn api.app:app --host 0.0.0.0 --port 8082

# Проверить что запущен
lsof -i :8082

# Проверить health
curl http://localhost:8082/health
```

Сервер требует настроенного `.env` на Mac с:
- `ANTHROPIC_AUTH_TOKEN=freecc` — ключ для авторизации
- `MESSAGING_PLATFORM=none` — Telegram polling отключён на Mac
- `DEEPSEEK_API_KEY=...` — провайдер для Claude запросов
- `MODEL=deepseek/deepseek-v4-pro`

---

## Диагностика

### Бот не отвечает

```sh
# Проверить сервис на VPS
ssh root@89.127.196.174 "systemctl status bot-manager"
ssh root@89.127.196.174 "journalctl -u bot-manager -n 50 --no-pager"
```

### "Локальный сервер недоступен"

```sh
# 1. Проверить туннель на Mac
launchctl list | grep autossh
cat /tmp/autossh-tunnel.err

# 2. Проверить порт на VPS
ssh root@89.127.196.174 "ss -tlnp | grep 18082"

# 3. Проверить локальный сервер
curl http://localhost:8082/health

# 4. Сквозной тест через туннель
ssh root@89.127.196.174 "curl -s -H 'x-api-key: freecc' http://localhost:18082/health"
```

### Telegram ошибка авторизации

Убедиться что `TELEGRAM_BOT_TOKEN` корректен — проверить через:
```sh
curl "https://api.telegram.org/bot<TOKEN>/getMe"
```

---

## Файловая структура

```
free-claude-code/
├── manager/
│   ├── __init__.py
│   ├── __main__.py        # python -m manager (точка входа)
│   ├── agent.py           # ManagerAgent — оркестратор
│   ├── tasks.py           # TaskStore — хранилище задач
│   ├── health.py          # HealthChecker
│   ├── intent.py          # IntentRouter (DeepSeek)
│   ├── scheduler.py       # DailyScheduler
│   └── tasks.json         # данные задач (не в git)
├── docs/deploy/
│   ├── RUNBOOK.md         # этот файл
│   ├── bot-manager.service        # systemd unit
│   ├── com.den.autossh-tunnel.plist  # macOS LaunchAgent
│   └── .env.vps.example   # шаблон .env для VPS
└── config/
    └── settings.py        # настройки (включая manager поля)
```
