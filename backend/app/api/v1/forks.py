"""Forks API: preview a level of the graph, start a fork, read its state, cancel it.

The manifest is always built on the server and every record is checked again
there; the client only names the root and the far records it wants.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.fork_lab import LabForkDenied, LabGoalMissing, build_lab_manifest
from app.core.deps import get_current_user, get_current_user_optional
from app.core.entity_registry import ENTITY_MODELS
from app.core.lab_access import get_entity_for_read
from app.core.entity_registry import STAGE_ENTITY_MODELS
from app.models.social import LabMember
from app.core.record_terms import TERMS
from app.db.session import get_db
from app.models.fork import Fork, ForkItem
from app.models.user import User
from app.schemas._strict import Short32, StrictIn
from app.services.fork_copy import TITLE_FIELD, ForkSourceDenied, planned_idmap
from app.services.fork_delete import ForkNotDeletable, delete_fork
from app.services.fork_graph import (
    FORK_MAX_ITEMS,
    FORK_ROOT_TYPES,
    ForkTooLarge,
    ForkUnreachable,
    build_manifest,
    preview_neighbors,
)
from app.services.fork_files import planned_size
from app.services.fork_origin import parent_item
from app.services.fork_publish import PublishDenied, publication_plan, publish
from app.services.fork_runner import FORK_MAX_BYTES, enqueue_fork, manifest_sources

log = logging.getLogger(__name__)

router = APIRouter(prefix="/forks", tags=["forks"])

# Forks one user may start per hour; set per deployment.
FORK_MAX_PER_HOUR = int(os.environ.get("FORK_MAX_PER_HOUR", "10"))


class NodeIn(StrictIn):
    type: Short32
    id: int


class ForkIn(StrictIn):
    type: Short32
    id: int
    token: Annotated[str, StringConstraints(min_length=8, max_length=64)]
    extra: list[NodeIn] = Field(default_factory=list, max_length=FORK_MAX_ITEMS)
    everything: bool = False  # все связанное по всей цепочке
    scope: Literal["all", "chosen"] = "all"  # только для лаборатории: вся или выбранная часть от цели
    name: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None  # название новой лаборатории


class ForkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    state: str
    source_type: str
    source_id: int
    root_type: str | None  # копия, получившаяся из источника; до готовности пусто
    root_id: int | None
    total_items: int
    done_items: int
    skipped_items: int
    total_bytes: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None


async def _by_token(db: AsyncSession, user_id: int, token: str) -> Fork | None:
    stmt = select(Fork).where(Fork.user_id == user_id, Fork.idempotency_token == token)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _own(db: AsyncSession, user: User, fork_id: int) -> Fork:
    stmt = select(Fork).where(Fork.id == fork_id, Fork.user_id == user.id)
    fork = (await db.execute(stmt)).scalar_one_or_none()
    if fork is None:
        raise HTTPException(404, "Ветка не найдена")
    return fork


@router.get("/preview")
async def preview_level(
    etype: str = Query(..., alias="type", max_length=32),
    id: int = Query(...),
    lab_id: int | None = Query(None),  # только записи этой лаборатории (выбор части лаборатории)
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await preview_neighbors(db, user, (etype, id), lab_id)
    except ForkSourceDenied:
        raise HTTPException(404, "Запись не найдена")


async def _person(db: AsyncSession, user_id: int | None) -> dict | None:
    user = await db.get(User, user_id) if user_id is not None else None
    return None if user is None else {"username": user.username, "display_name": user.display_name}


async def _lab_for_origin(db: AsyncSession, lab_id: int, viewer_id: int | None) -> int:
    """Лаборатория видна, если она публична или зритель в ней участник. Возвращает ее владельца."""
    lab = await db.get(STAGE_ENTITY_MODELS["lab"], lab_id)
    if lab is not None and not lab.is_public:
        member = viewer_id is not None and (await db.execute(
            select(LabMember.user_id).where(LabMember.lab_id == lab_id, LabMember.user_id == viewer_id)
        )).first() is not None
        if not member:
            lab = None
    if lab is None:
        raise HTTPException(404, "Лаборатория не найдена")
    return lab.owner_id


async def _source_ref(db: AsyncSession, item: ForkItem, viewer_id: int | None) -> dict | None:
    if item.source_type == "lab":
        try:
            await _lab_for_origin(db, item.source_id, viewer_id)
        except HTTPException:
            return None  # лаборатория зрителю не видна или удалена
        lab = await db.get(STAGE_ENTITY_MODELS["lab"], item.source_id)
        return {"type": "lab", "id": item.source_id, "title": lab.name}
    try:
        obj = await get_entity_for_read(db, ENTITY_MODELS[item.source_type], item.source_id, viewer_id)
    except HTTPException:
        return None  # источник зрителю не виден
    return {"type": item.source_type, "id": item.source_id, "title": getattr(obj, TITLE_FIELD[item.source_type])}


@router.get("/origin/{entity_type}/{entity_id}")
async def record_origin(
    entity_type: str,
    entity_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    """Происхождение записи для ее страницы; null, если запись не копия. Авторы видны всем, кому видна
    копия (условия требуют указывать автора), ссылка на источник — только тому, кому виден источник."""
    viewer_id = user.id if user else None
    if entity_type == "lab":
        owner_id = await _lab_for_origin(db, entity_id, viewer_id)
    else:
        model = ENTITY_MODELS.get(entity_type)
        if model is None:
            raise HTTPException(404, "Не найдено")
        owner_id = (await get_entity_for_read(db, model, entity_id, viewer_id)).user_id
    item = await parent_item(db, entity_type, entity_id)
    if item is None:
        return None
    theirs = item.inherited or {}
    closed = bool(theirs.get("closed"))
    level = None if closed or not theirs else {k: theirs.get(k) for k in ("status", "maturity", "history")}
    return {
        "forked_at": item.created_at,
        "fork_id": item.fork_id if viewer_id == owner_id else None,
        "from_own": item.origin_author_id == owner_id,
        "author": await _person(db, item.origin_author_id),
        "source_author": await _person(db, item.source_author_id),
        "source": await _source_ref(db, item, viewer_id),
        "terms": item.source_terms,
        "terms_url": TERMS.get(item.source_terms, {}).get("url"),
        "inherited": level,
        "closed_before_fork": closed,
    }


async def _manifest(db: AsyncSession, user: User, etype: str, eid: int, extra: list[NodeIn],
                    everything: bool = False, scope: str = "all", name: str | None = None) -> dict:
    if etype in ENTITY_MODELS and etype not in FORK_ROOT_TYPES:
        raise HTTPException(400, detail={"code": "root_type"})
    try:
        if etype == "lab":
            return await build_lab_manifest(db, user, eid, scope=scope, name=name,
                                            extra=[(n.type, n.id) for n in extra], everything=everything)
        return await build_manifest(db, user, (etype, eid), [(n.type, n.id) for n in extra], everything=everything)
    except LabForkDenied:
        raise HTTPException(404, "Лаборатория не найдена")
    except LabGoalMissing:
        raise HTTPException(400, detail={"code": "lab_goal"})
    except ForkSourceDenied:
        raise HTTPException(404, "Запись не найдена")
    except ForkUnreachable:
        raise HTTPException(400, "Выбранная запись не связана с исходной или недоступна")
    except ForkTooLarge as e:
        raise HTTPException(413, "Слишком много записей для одной ветки. Выберите меньше связанных записей.") from e


class EstimateIn(StrictIn):
    type: Short32
    id: int
    extra: list[NodeIn] = Field(default_factory=list, max_length=FORK_MAX_ITEMS)
    everything: bool = False  # все связанное по всей цепочке
    scope: Literal["all", "chosen"] = "all"  # только для лаборатории


@router.post("/estimate")
async def estimate_fork(body: EstimateIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Что скопируется, до запуска. Ничего не пишет; при запуске лимиты проверяются заново."""
    try:
        manifest = await _manifest(db, user, body.type, body.id, body.extra, body.everything, body.scope)
    except HTTPException as e:
        over = e.__cause__
        if not isinstance(over, ForkTooLarge):
            raise
        # не помещается: это ответ на вопрос «что получится», а не ошибка запроса
        return {"records": over.count, "max_records": over.limit,
                "files": 0, "bytes": 0, "max_bytes": FORK_MAX_BYTES, "fits": False}
    idmap = await planned_idmap(db, user.id, manifest_sources(manifest))
    count, size = await planned_size(db, idmap)
    return {"records": len(manifest["items"]), "max_records": FORK_MAX_ITEMS,
            "files": count, "bytes": size, "max_bytes": FORK_MAX_BYTES, "fits": size <= FORK_MAX_BYTES,
            "closed_by_others": manifest.get("closed_by_others", 0),
            "results": len(manifest.get("results", []))}


class PublishItemIn(StrictIn):
    type: Short32
    id: int


class PublishIn(StrictIn):
    items: list[PublishItemIn] = Field(min_length=1, max_length=FORK_MAX_ITEMS)


async def _ready(db: AsyncSession, user: User, fork_id: int) -> Fork:
    fork = await _own(db, user, fork_id)
    if fork.state != "ready":
        raise HTTPException(409, detail={"code": "not_ready"})
    return fork


@router.get("/{fork_id}/publication")
async def publication(fork_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"items": await publication_plan(db, user, await _ready(db, user, fork_id))}


@router.post("/{fork_id}/publish")
async def publish_fork(fork_id: int, body: PublishIn, user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    fork = await _ready(db, user, fork_id)
    try:
        count = await publish(db, user, fork, [(i.type, i.id) for i in body.items])
    except PublishDenied as e:
        raise HTTPException(409, detail={"code": e.code})
    return {"published": count}


@router.get("", response_model=list[ForkOut])
async def list_forks(
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await db.execute(select(Fork).where(Fork.user_id == user.id).order_by(Fork.id.desc()).limit(limit))
    return rows.scalars().all()


@router.get("/{fork_id}", response_model=ForkOut)
async def get_fork(fork_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _own(db, user, fork_id)


@router.post("", response_model=ForkOut, status_code=202)
async def create_fork(body: ForkIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if body.type != "lab" and (body.name is not None or body.scope != "all"):
        raise HTTPException(400, detail={"code": "lab_only"})
    existing = await _by_token(db, user.id, body.token)
    if existing is not None:
        if (existing.source_type, existing.source_id) != (body.type, body.id):
            raise HTTPException(409, "Этот ключ запроса уже использован для другой записи")
        return existing

    since = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = (
        await db.execute(select(func.count()).select_from(Fork).where(Fork.user_id == user.id, Fork.created_at > since))
    ).scalar_one()
    if recent >= FORK_MAX_PER_HOUR:
        raise HTTPException(429, "Слишком много ветвлений за последний час. Попробуйте чуть позже.")

    manifest = await _manifest(db, user, body.type, body.id, body.extra, body.everything, body.scope, body.name)

    fork = Fork(
        user_id=user.id,
        idempotency_token=body.token,
        source_type=body.type,
        source_id=body.id,
        manifest=manifest,
        total_items=len(manifest["items"]),
    )
    db.add(fork)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await _by_token(db, user.id, body.token)
        if existing is None:
            raise
        return existing
    await db.refresh(fork)
    try:
        await enqueue_fork(fork.id)
    except Exception:
        log.exception("could not queue fork %s; the worker will find it", fork.id)
    return fork


@router.post("/{fork_id}/cancel", response_model=ForkOut)
async def cancel_fork(fork_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    fork = await _own(db, user, fork_id)
    res = await db.execute(
        update(Fork).where(Fork.id == fork.id, Fork.state == "copying").values(state="cancelled", finished_at=func.now())
    )
    await db.commit()
    await db.refresh(fork)
    if res.rowcount == 0 and fork.state != "cancelled":
        raise HTTPException(409, "Ветка уже готова или завершилась с ошибкой, отменять нечего")
    return fork


@router.delete("/{fork_id}")
async def delete_fork_route(fork_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    fork = await _own(db, user, fork_id)
    try:
        res = await delete_fork(db, user, fork)
    except ForkNotDeletable:
        raise HTTPException(409, "Удалять можно только готовую ветку; копирующуюся сначала отмените")
    out = {"state": "deleted", "deleted": res.deleted, "skipped": res.skipped}
    if res.lab is not None:  # только у ветки лаборатории: у ветки записи ответ прежний
        out["lab"] = res.lab
    return out
