"""Entry point: Telegram Multi-Channel Video Manager (aiogram 3 + SQLite, Render-ready)."""
import asyncio
import logging

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent
from aiogram.fsm.storage.memory import MemoryStorage
from aiohttp import web

from config import Config, load_config
from database import Database
from handlers import admin, batch, captions, channels, library, publishing, settings, statistics, videos, file_store, quality_post
from services.progress_service import ProgressService
from services.publishing_service import PublishingService
from utils.auth import AuthMiddleware
from utils.logger import setup_logging

log = logging.getLogger("bot")


async def start_health_server(port: int) -> web.AppRunner:
    """Render web services must listen on $PORT. Also used by uptime pingers."""
    async def ok(_):
        return web.Response(text="OK")

    app = web.Application()
    app.router.add_get("/", ok)
    app.router.add_get("/health", ok)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Health server listening on port %s", port)
    return runner


async def keepalive_loop(url: str) -> None:
    """Pings our own public URL so Render's free tier does not spin the service down."""
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        while True:
            await asyncio.sleep(600)
            try:
                async with session.get(f"{url}/health") as r:
                    log.debug("keepalive %s", r.status)
            except Exception as e:
                log.warning("keepalive failed: %s", e)


async def backup_loop(bot: Bot, db: Database, cfg: Config) -> None:
    while True:
        await asyncio.sleep(cfg.backup_hours * 3600)
        try:
            await settings.send_backup(bot, db, cfg.owner_id, "(automatic)")
        except Exception:
            log.exception("Automatic backup failed")


async def on_update_error(event: ErrorEvent, bot: Bot, cfg: Config) -> bool:
    """Log handler failures and notify the owner instead of silently failing."""
    exc = event.exception
    log.error(
        "Update %s failed: %s: %s",
        getattr(event.update, "update_id", "unknown"),
        type(exc).__name__,
        str(exc)[:1200],
        exc_info=exc,
    )
    try:
        await bot.send_message(
            cfg.owner_id,
            "⚠️ <b>Bot handler error</b>\n"
            f"Update: <code>{getattr(event.update, 'update_id', 'unknown')}</code>\n"
            f"Error: <code>{type(exc).__name__}</code>\n"
            f"<code>{str(exc)[:700]}</code>\n\n"
            "Please check the Render logs for the full traceback.",
        )
    except Exception:
        log.exception("Could not send the error notification to the owner")
    return True


async def main() -> None:
    cfg = load_config()
    setup_logging(cfg.log_level)

    db = Database(cfg.db_path)
    await db.connect()
    await db.ensure_owner(cfg.owner_id)
    await db.set_setting("timezone", await db.get_setting("timezone", "") or cfg.default_tz)

    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.errors.register(on_update_error, cfg=cfg)
    publisher = PublishingService(bot, db, ProgressService())
    dp["db"], dp["cfg"], dp["publisher"] = db, cfg, publisher

    dp.message.outer_middleware(AuthMiddleware())
    dp.callback_query.outer_middleware(AuthMiddleware())
    for module in (file_store, quality_post, admin, channels, batch, videos, captions, publishing, library, statistics, settings):
        dp.include_router(module.router)

    runner = await start_health_server(cfg.port)
    tasks = [asyncio.create_task(publisher.run_scheduler()), asyncio.create_task(file_store.cleanup_loop(bot, db))]
    if cfg.keepalive_url:
        tasks.append(asyncio.create_task(keepalive_loop(cfg.keepalive_url)))
    if cfg.backup_hours > 0:
        tasks.append(asyncio.create_task(backup_loop(bot, db, cfg)))

    try:
        me = await bot.get_me()
        log.info("Telegram connection OK. Bot started as @%s (owner_id=%s)", me.username, cfg.owner_id)
        try:
            await bot.send_message(cfg.owner_id, f"✅ <b>Bot is online</b>\n@{me.username}\nSend /ping to test replies.")
        except Exception:
            log.exception("Bot started, but startup notification to OWNER_ID failed")
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        for t in tasks:
            t.cancel()
        await runner.cleanup()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Bot stopped")
    except Exception:
        logging.basicConfig(level=logging.INFO)
        log.exception("Fatal startup/runtime error. Check environment variables and Render logs.")
        raise
