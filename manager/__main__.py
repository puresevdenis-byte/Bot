"""Standalone entry point for VPS deployment: python -m manager"""

import asyncio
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
    log_path = manager_dir / "server.log"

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
        local_server_api_key=settings.local_server_api_key,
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
    except asyncio.CancelledError:
        pass
    finally:
        logger.info("Shutting down Bot Manager...")
        try:
            await scheduler.stop()
        except Exception:
            logger.exception("scheduler.stop() failed during shutdown")
        await platform.stop()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
