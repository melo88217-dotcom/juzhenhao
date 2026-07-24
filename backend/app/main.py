import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import Base, SessionLocal, engine, ensure_schema_compatibility
from .routers import accounts, assets, audit, auth, dashboard, data_export, executors, interactions, matrix_assets, settings as settings_router, tasks, users, videos
from .seed import initialize_database
from .services.task_queue import run_scheduler_tick
from .services.collection_schedule import get_collection_schedule


logger = logging.getLogger("zhiyamedia.scheduler")
request_logger = logging.getLogger("zhiyamedia.requests")
settings = get_settings()


def run_scheduler_iteration() -> None:
    """Run synchronous database work outside the asyncio request loop."""
    with SessionLocal() as db:
        try:
            collection_schedule = get_collection_schedule(db)
            business_clock = datetime.now(ZoneInfo(collection_schedule.timezone)).replace(tzinfo=None)
            queued = run_scheduler_tick(
                db,
                local_now=business_clock,
                sync_hour=settings.daily_sync_hour,
                schedule_times=collection_schedule.times,
                collection_enabled=collection_schedule.enabled,
            )
            db.commit()
            if any(queued.values()):
                logger.info("Scheduler queued work: %s", queued)
        except Exception:
            db.rollback()
            logger.exception("Scheduler tick failed")


async def scheduler_worker() -> None:
    while True:
        await asyncio.to_thread(run_scheduler_iteration)
        await asyncio.sleep(settings.scheduler_poll_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_compatibility(engine)
    with SessionLocal() as db:
        initialize_database(db)
    scheduler_task = asyncio.create_task(scheduler_worker()) if settings.scheduler_enabled else None
    try:
        yield
    finally:
        if scheduler_task:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_server_errors(request, call_next):
    try:
        response = await call_next(request)
    except Exception:
        request_logger.exception("Unhandled request failure: %s %s", request.method, request.url.path)
        raise
    if response.status_code >= 500:
        request_logger.error("Server error %s: %s %s", response.status_code, request.method, request.url.path)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for api_router in (
    auth.router,
    dashboard.router,
    accounts.router,
    videos.router,
    interactions.router,
    matrix_assets.router,
    assets.router,
    tasks.router,
    executors.router,
    audit.router,
    data_export.router,
    users.router,
    settings_router.router,
):
    app.include_router(api_router, prefix="/api")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": settings.app_name, "version": "0.1.0"}
