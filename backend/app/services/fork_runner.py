"""Background executor for forks.

Copies everything a fork's manifest names in one transaction, so the copies
appear all at once or not at all. The fork row carries the visible state
(copying, ready, failed, cancelled). Cancelling flips the row; the executor
notices just before committing, rolls everything back and removes the files it
wrote. Failures are stored as short codes for the interface to translate.
A crash after files are written leaves those files behind: nothing collects them.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.fork_lab import copy_lab
from app.services.fork_mentions import remap_copied_mentions
from app.db.redis import redis_client
from app.models.fork import Fork, ForkItem
from app.models.user import User
from app.services.fork_copy import ForkSourceDenied, copy_records
from app.services.fork_files import (
    ForkFilesTooLarge,
    copy_comment_images,
    copy_files,
    discard_files,
    planned_size,
)
from app.services.fork_graph import manifest_sources
from app.services.lab_checkpoints import LAB_BUDGET_BYTES

log = logging.getLogger(__name__)

QUEUE_KEY = "fork:queue"
# A claim older than this may be taken over (the executor that made it is presumed dead).
FORK_STALE_SECONDS = int(os.environ.get("FORK_STALE_SECONDS", "300"))
# A fork must fit the budget a laboratory would have.
FORK_MAX_BYTES = LAB_BUDGET_BYTES

ERR_SOURCE_UNAVAILABLE = "source_unavailable"
ERR_FILES_TOO_LARGE = "files_too_large"
ERR_INTERNAL = "internal"
FORK_ERRORS = (ERR_SOURCE_UNAVAILABLE, ERR_FILES_TOO_LARGE, ERR_INTERNAL)


class _Cancelled(Exception):
    pass


async def enqueue_fork(fork_id: int) -> None:
    await redis_client.rpush(QUEUE_KEY, json.dumps({"fork_id": fork_id}))


async def _claim(db: AsyncSession, fork_id: int) -> bool:
    stale = func.now() - timedelta(seconds=FORK_STALE_SECONDS)
    res = await db.execute(
        update(Fork)
        .where(Fork.id == fork_id, Fork.state == "copying", or_(Fork.heartbeat_at.is_(None), Fork.heartbeat_at < stale))
        .values(heartbeat_at=func.now())
    )
    await db.commit()
    return res.rowcount == 1


async def run_fork(db: AsyncSession, fork_id: int) -> str:
    """Run one fork; return its final state, or "skipped" / "missing" if it was not ours to run."""
    if not await _claim(db, fork_id):
        state = (await db.execute(select(Fork.state).where(Fork.id == fork_id))).scalar_one_or_none()
        await db.rollback()
        return "missing" if state is None else ("skipped" if state == "copying" else state)

    code: str | None = None
    written: list[str] = []
    try:
        fork = await db.get(Fork, fork_id)
        await db.refresh(fork)
        user = await db.get(User, fork.user_id)
        if fork.source_type == "lab":
            idmap = await copy_lab(db, fork, user)
        else:
            idmap = await copy_records(db, fork, user, manifest_sources(fork.manifest))
        await remap_copied_mentions(db, fork)
        _, total = await planned_size(db, idmap)
        if total > FORK_MAX_BYTES:
            raise ForkFilesTooLarge(total, FORK_MAX_BYTES)
        result = await copy_files(db, user, idmap, max_bytes=FORK_MAX_BYTES)
        written = list(result.written)
        result2 = await copy_comment_images(db, user, idmap, max_bytes=FORK_MAX_BYTES)
        written.extend(result2.written)
        root_id = (await db.execute(
            select(ForkItem.entity_id).where(ForkItem.fork_id == fork_id, ForkItem.source_type == fork.source_type,
                                             ForkItem.source_id == fork.source_id)
        )).scalar_one()
        done = await db.execute(
            update(Fork)
            .where(Fork.id == fork_id, Fork.state == "copying")
            .values(
                state="ready",
                root_type=fork.source_type, root_id=root_id,
                done_items=sum(1 for etype, _ in idmap if etype != "comment"),
                skipped_items=result.skipped + result2.skipped,
                total_bytes=result.total_bytes + result2.total_bytes,
                finished_at=func.now(),
                error=None,
            )
        )
        if done.rowcount != 1:
            raise _Cancelled
        await db.commit()
        return "ready"
    except _Cancelled:
        pass
    except ForkSourceDenied:
        code = ERR_SOURCE_UNAVAILABLE
    except ForkFilesTooLarge:
        code = ERR_FILES_TOO_LARGE
    except Exception:
        log.exception("fork %s failed", fork_id)
        code = ERR_INTERNAL

    await db.rollback()
    discard_files(written)
    if code is None:
        return "cancelled"
    await db.execute(
        update(Fork)
        .where(Fork.id == fork_id, Fork.state == "copying")
        .values(state="failed", error=code, finished_at=func.now())
    )
    await db.commit()
    return "failed"


async def requeue_stuck(db: AsyncSession) -> list[int]:
    """Queue again forks whose executor vanished or whose queue message was lost."""
    cutoff = func.now() - timedelta(seconds=FORK_STALE_SECONDS)
    stuck = or_(Fork.heartbeat_at < cutoff, and_(Fork.heartbeat_at.is_(None), Fork.created_at < cutoff))
    rows = await db.execute(select(Fork.id).where(Fork.state == "copying", stuck).order_by(Fork.id))
    ids = list(rows.scalars().all())
    await db.rollback()
    for fork_id in ids:
        await enqueue_fork(fork_id)
    return ids
