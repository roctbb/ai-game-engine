import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.api.router import api_router
from app.dependencies import get_container
from shared.api.errors import install_exception_handlers
from shared.config.settings import settings

logger = logging.getLogger(__name__)
_matchmaking_task: asyncio.Task[None] | None = None


async def _execution_maintenance_loop() -> None:
    while True:
        await asyncio.sleep(1)
        try:
            await asyncio.to_thread(get_container().execution.dispatch_pending_runs, background=True)
            await asyncio.to_thread(get_container().training_lobby.flush_duel_maintenance)
        except Exception:
            logger.exception("Execution maintenance failed")


async def _guard_monitor_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(get_container().guard.poll_all)
        except Exception:
            logger.exception("Guard monitoring failed")
        await asyncio.sleep(max(1, settings.guard_poll_interval_seconds))


async def start_training_lobby_matchmaking_loop() -> None:
    global _matchmaking_task
    if not settings.training_lobby_auto_matchmaking_enabled:
        return
    if _matchmaking_task is not None and not _matchmaking_task.done():
        return
    _matchmaking_task = asyncio.create_task(_training_lobby_matchmaking_loop())


async def stop_training_lobby_matchmaking_loop() -> None:
    global _matchmaking_task
    if _matchmaking_task is None:
        return
    _matchmaking_task.cancel()
    with suppress(asyncio.CancelledError):
        await _matchmaking_task
    _matchmaking_task = None


async def _training_lobby_matchmaking_loop() -> None:
    interval = max(settings.training_lobby_auto_matchmaking_interval_seconds, 0.25)
    while True:
        try:
            await asyncio.to_thread(get_container().training_lobby.run_due_matchmaking_cycles)
        except Exception:
            logger.exception("Training lobby auto-matchmaking tick failed")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await start_training_lobby_matchmaking_loop()
    maintenance = asyncio.create_task(_execution_maintenance_loop())
    guard_monitor = asyncio.create_task(_guard_monitor_loop())
    try:
        yield
    finally:
        guard_monitor.cancel()
        with suppress(asyncio.CancelledError):
            await guard_monitor
        maintenance.cancel()
        with suppress(asyncio.CancelledError):
            await maintenance
        await stop_training_lobby_matchmaking_loop()
        close_scheduler = getattr(get_container().scheduler, "close", None)
        if close_scheduler is not None:
            close_scheduler()


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)
install_exception_handlers(app)
app.include_router(api_router, prefix="/api/v1")
