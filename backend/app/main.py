from contextlib import asynccontextmanager
from datetime import timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import os
from app.core.config import settings
from app.services.ai import AIUnavailable
from app.api.v1 import fork_merge_api
from app.api.v1 import notifications
from app.api.v1 import scales, auth, observations, hypotheses, predictions, worldview, questions, tasks, graph, stats, search, labs, feed, sources, all_sources, comments, users, messages, global_graph, presence, i18n, images, attachments, contradictions, results, entity_stage, entity_visibility, entity_competing, entity_field_link, link_batch, entity_preview, undo, lab_checkpoints, maturity_model, privacy_facts

scheduler = AsyncIOScheduler()

# Утвержденное расписание планировщика (UTC). Ключ — id джоба, значение —
# часы и минуты срабатывания. run_anchor_upgrade запускается четыре раза в
# сутки (часы через запятую), остальные — один раз в сутки. Часы и минуты
# берутся только из этого словаря.
SCHEDULE_UTC: dict[str, dict[str, int | str]] = {
    "prediction_reminders": {"hour": 6, "minute": 0},
    "fork_update_emails": {"hour": 6, "minute": 5},
    "contradiction_recheck": {"hour": 3, "minute": 0},
    "attachment_gc": {"hour": 3, "minute": 10},
    "attachment_version_gc": {"hour": 3, "minute": 20},
    "checkpoint_blob_gc": {"hour": 3, "minute": 30},
    "checkpoint_anchor": {"hour": 3, "minute": 40},
    "checkpoint_anchor_upgrade": {"hour": "1,7,13,19", "minute": 15},
}


def setup_scheduler_jobs(scheduler: AsyncIOScheduler) -> None:
    """Регистрирует джобы планировщика по утвержденному расписанию (UTC).

    Только cron: нет interval, нет next_run_time (первое срабатывание —
    следующее по cron после старта). misfire_grace_time=600, coalesce=True,
    max_instances=1.
    """
    from app.services.prediction_reminders import send_due_prediction_reminders
    from app.services.contradiction_recheck import run_delayed_recheck
    from app.services.attachment_gc import run_attachment_gc, run_attachment_version_gc
    from app.services.checkpoint_gc import run_checkpoint_blob_gc
    from app.services.checkpoint_anchor import run_anchor_round, run_anchor_upgrade
    from app.services.fork_updates_mail import send_fork_update_emails

    jobs = [
        (send_due_prediction_reminders, "prediction_reminders"),
        (send_fork_update_emails, "fork_update_emails"),
        (run_delayed_recheck, "contradiction_recheck"),
        (run_attachment_gc, "attachment_gc"),
        (run_attachment_version_gc, "attachment_version_gc"),
        (run_checkpoint_blob_gc, "checkpoint_blob_gc"),
        (run_anchor_round, "checkpoint_anchor"),
        (run_anchor_upgrade, "checkpoint_anchor_upgrade"),
    ]
    for func, job_id in jobs:
        spec = SCHEDULE_UTC[job_id]
        trigger = CronTrigger(
            hour=spec["hour"], minute=spec["minute"], second=0, timezone=timezone.utc
        )
        scheduler.add_job(
            func,
            trigger,
            id=job_id,
            misfire_grace_time=600,
            coalesce=True,
            max_instances=1,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Схема БД теперь полностью управляется Alembic-миграциями
    # (см. entrypoint.sh — `alembic upgrade head` выполняется перед стартом
    # uvicorn). Base.metadata.create_all() отсюда убран: раньше это был
    # второй источник истины по схеме — новая таблица могла тихо
    # появиться при рестарте контейнера без соответствующей миграции.
    from app.core.config import log_config_warnings
    log_config_warnings()
    setup_scheduler_jobs(scheduler)
    scheduler.start()
    # После смены модели эмбеддингов старые векторы не участвуют в поиске — покажем это в логе при старте.
    from app.services.embeddings import log_stale_embeddings
    await log_stale_embeddings()
    yield
    scheduler.shutdown()


app = FastAPI(
    title="Meridian API",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan,
)

@app.exception_handler(AIUnavailable)
async def _ai_unavailable_handler(request, exc):
    """Любой эндпоинт, где ИИ не ответил: 503 с понятным текстом. Текст исходной ошибки клиенту не уходит."""
    return JSONResponse(status_code=503, content={"detail": AIUnavailable.USER_MESSAGE})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.v1 import forks, personal_cores, trash

for router in [
    auth.router,
    trash.router,
    scales.router,
    observations.router,
    hypotheses.router,
    predictions.router,
    worldview.router,
    questions.router,
    tasks.router,
    graph.router,
    stats.router,
    search.router,
    labs.router,
    feed.router,
    sources.router,
    images.router,
    attachments.router,
    all_sources.router,
    comments.router,
    notifications.router,
    fork_merge_api.router,
    users.router,
    messages.router,
    global_graph.router,
    presence.router,
    i18n.router,
    contradictions.router,
    results.router,
    entity_stage.router,
    entity_visibility.router,
    entity_competing.router,
    entity_field_link.router,
    link_batch.router,
    entity_preview.router,
    undo.router,
    lab_checkpoints.router,
    maturity_model.router,
    privacy_facts.router,
    personal_cores.router,
    forks.router,
]:
    app.include_router(router, prefix="/api/v1")


os.makedirs("uploads/avatars", exist_ok=True)
os.makedirs("uploads/entity_images", exist_ok=True)
app.mount("/api/uploads", StaticFiles(directory="uploads"), name="uploads")


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}



