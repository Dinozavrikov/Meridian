"""Слияние обновлений оригинала в ветку: просмотр и решения по записям. Проект: backend/docs/NOTIFICATIONS.md."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas._strict import Short32, StrictIn
from app.services import fork_merge
from app.services.entity_postprocess import run_entity_postprocessing_background
from app.services.fork_merge import MergeError

router = APIRouter(prefix="/forks", tags=["forks"])


class NodeBody(StrictIn):
    type: Short32
    id: int


def _http(e: MergeError) -> HTTPException:
    return HTTPException(e.status, detail={"code": e.code})


@router.get("/{fork_id}/updates")
async def fork_updates_view(fork_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        fork = await fork_merge.owned_fork(db, user, fork_id)
        return await fork_merge.updates_view(db, user, fork)
    except MergeError as e:
        raise _http(e)


@router.post("/{fork_id}/updates/accept")
async def fork_update_accept(fork_id: int, body: NodeBody, background_tasks: BackgroundTasks,
                             user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        fork = await fork_merge.owned_fork(db, user, fork_id)
        copy_id, text = await fork_merge.accept(db, user, fork, body.type, body.id)
    except MergeError as e:
        raise _http(e)
    if text:
        background_tasks.add_task(run_entity_postprocessing_background, user.id, body.type, copy_id, text)
    return {"ok": True}


@router.post("/{fork_id}/updates/keep")
async def fork_update_keep(fork_id: int, body: NodeBody, user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    try:
        fork = await fork_merge.owned_fork(db, user, fork_id)
        await fork_merge.keep(db, user, fork, body.type, body.id)
    except MergeError as e:
        raise _http(e)
    return {"ok": True}


@router.post("/{fork_id}/updates/add")
async def fork_update_add(fork_id: int, body: NodeBody, user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    try:
        fork = await fork_merge.owned_fork(db, user, fork_id)
        copy_id = await fork_merge.add(db, user, fork, body.type, body.id)
    except MergeError as e:
        raise _http(e)
    return {"ok": True, "copy_id": copy_id}


@router.post("/{fork_id}/updates/dismiss")
async def fork_update_dismiss(fork_id: int, body: NodeBody, user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    try:
        fork = await fork_merge.owned_fork(db, user, fork_id)
        await fork_merge.dismiss(db, user, fork, body.type, body.id)
    except MergeError as e:
        raise _http(e)
    return {"ok": True}
