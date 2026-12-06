from datetime import timezone
from datetime import datetime, timedelta
import pytest
from sqlalchemy import select, func
from app.db.session import AsyncSessionLocal
from app.models.entities import Prediction, PredictionCalibrationResidue as Residue
from app.models.social import Lab
from app.services.calibration_source import (
    calibration_rows, rows_for_lab_by_user, calibration_status_counts, deleted_unverified_count,
)
from app.services.soft_delete import purge_entity

CLOSED = "подтвердился"


async def _mk_user(db, username="fork-u"):
    from app.models.user import User
    from app.core.security import hash_password
    user = User(
        username=username, email=f"{username}@example.com",
        password_hash=hash_password("pass12345"), display_name=username,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _mk_pred(db, uid, lab_id, *, slug, status, confidence, calibration_source):
    p = Prediction(
        user_id=uid, lab_id=lab_id, slug=slug,
        title=f"T-{slug}", text="x",
        date_created="2026-09-24",
        expected_check_date=datetime.now(timezone.utc) + timedelta(days=1),
        status=status, confidence=confidence, calibration_source=calibration_source,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.fork import FORK_STATES, Fork, ForkItem


async def _mk_fork(db, uid, token="tok-1"):
    f = Fork(user_id=uid, idempotency_token=token, source_type="prediction", source_id=1)
    db.add(f)
    await db.commit()
    await db.refresh(f)
    return f


async def _mk_copy(db, uid, slug):
    return await _mk_pred(db, uid, None, slug=slug, status=CLOSED, confidence=50, calibration_source="fork")


@pytest.mark.asyncio
async def test_fork_defaults():
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        f = await _mk_fork(db, u.id)
        assert f.state == FORK_STATES[0]
        assert (f.total_items, f.done_items, f.skipped_items, f.total_bytes) == (0, 0, 0, 0)
        assert f.created_at is not None and f.heartbeat_at is None


@pytest.mark.asyncio
async def test_fork_token_unique_per_user():
    async with AsyncSessionLocal() as db:
        u1 = await _mk_user(db)
        u2 = await _mk_user(db, "fork-u2")
        await _mk_fork(db, u1.id, "same")
        await _mk_fork(db, u2.id, "same")   # другой пользователь с тем же токеном: можно
        await _mk_fork(db, u1.id, "other")  # тот же пользователь, другой токен: можно
        with pytest.raises(IntegrityError):
            await _mk_fork(db, u1.id, "same")


@pytest.mark.asyncio
async def test_fork_item_unique_source_and_copy():
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        fid = (await _mk_fork(db, u.id)).id
        a_id = (await _mk_copy(db, u.id, "fi-a")).id
        b_id = (await _mk_copy(db, u.id, "fi-b")).id
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=a_id, source_type="prediction", source_id=10))
        await db.commit()
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=b_id, source_type="prediction", source_id=10))
        with pytest.raises(IntegrityError):   # тот же источник в том же форке второй раз
            await db.commit()
        await db.rollback()
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=a_id, source_type="prediction", source_id=11))
        with pytest.raises(IntegrityError):   # у одной копии два происхождения
            await db.commit()


@pytest.mark.asyncio
async def test_user_delete_removes_forks_and_items():
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        uid = u.id
        fid = (await _mk_fork(db, uid)).id
        pid = (await _mk_copy(db, uid, "cas-a")).id
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=pid, source_type="prediction", source_id=5))
        await db.commit()
        await db.delete(u)
        await db.commit()
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Fork).where(Fork.id == fid)) == 0
        assert await db.scalar(select(func.count()).select_from(ForkItem).where(ForkItem.fork_id == fid)) == 0


@pytest.mark.asyncio
async def test_source_author_set_null_on_user_delete():
    async with AsyncSessionLocal() as db:
        owner = await _mk_user(db)
        author = await _mk_user(db, "fork-author")
        oid = owner.id
        fid = (await _mk_fork(db, oid)).id
        pid = (await _mk_copy(db, oid, "sn-a")).id
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=pid, source_type="prediction",
                        source_id=7, source_author_id=author.id))
        await db.commit()
        await db.delete(author)
        await db.commit()
    async with AsyncSessionLocal() as db:
        it = (await db.scalars(select(ForkItem).where(ForkItem.fork_id == fid))).one()
        assert it.source_author_id is None, "автор обезличен"
        assert it.source_id == 7 and it.entity_id == pid, "строка происхождения осталась"


@pytest.mark.asyncio
async def test_hard_delete_of_copy_removes_its_provenance():
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        fid = (await _mk_fork(db, u.id)).id
        pid = (await _mk_copy(db, u.id, "pc-a")).id
        db.add(ForkItem(fork_id=fid, entity_type="prediction", entity_id=pid, source_type="prediction", source_id=3))
        await db.commit()
    async with AsyncSessionLocal() as db:
        await db.delete(await db.get(Prediction, pid))
        await db.commit()
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(ForkItem).where(ForkItem.fork_id == fid)) == 0
