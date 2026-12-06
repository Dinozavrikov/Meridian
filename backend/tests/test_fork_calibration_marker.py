"""Маркерные тесты калибровки для ветвления (fork, backend/docs/FORKING.md).

Скопированный прогноз (`calibration_source = "fork"`) никогда не попадает в
калибровку, остаток PredictionCalibrationResidue для него не пишется, а
deleted_unverified_count его не считает. Требуется Alembic-миграция,
добавляющая колонку calibration_source на Prediction (уже применена:
backend/alembic/versions/6e2322ff4e49_add_prediction_calibration_source.py).

Красное доказательство: если убрать условие исключения
calibration_source = "fork" из calibration_rows, копия попадет в калибровку и
тест test_1_copy_excluded_from_calibration упадет (B окажется среди строк).
"""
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

UNVERIFIED = "не проверен"
CLOSED = "подтвердился"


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


async def _mk_lab(db, uid):
    lab = Lab(owner_id=uid, name="fork-lab", slug="fork-lab", is_public=False)
    db.add(lab)
    await db.commit()
    await db.refresh(lab)
    return lab


@pytest.mark.asyncio
async def test_1_copy_excluded_from_calibration():
    """Копия прогноза (calibration_source="fork") не попадает в калибровку,
    оригинал (calibration_source=NULL) — попадает."""
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        lab = await _mk_lab(db, u.id)
        a = await _mk_pred(db, u.id, lab.id, slug="fork-a", status=CLOSED, confidence=80,
                           calibration_source=None)
        b = await _mk_pred(db, u.id, lab.id, slug="fork-b", status=CLOSED, confidence=33,
                           calibration_source="fork")

    async with AsyncSessionLocal() as db:
        rows = await calibration_rows(db, u.id, u.id)
        assert (a.confidence, a.status) in rows, "оригинал должен быть в калибровке"
        assert (b.confidence, b.status) not in rows, "копия не должна быть в калибровке"

        by_user = await rows_for_lab_by_user(db, lab.id)
        assert (a.confidence, a.status) in by_user.get(u.id, []), "оригинал в лидерборде лабы"
        assert (b.confidence, b.status) not in by_user.get(u.id, []), "копия не в лидерборде лабы"

        counts = await calibration_status_counts(db, u.id)
        assert counts.get(CLOSED) == 1, "в статусах считается только оригинал"

    # красное доказательство: убрать _not_fork_prediction из calibration_rows ->
    # b окажется среди строк и assert выше упадет


@pytest.mark.asyncio
async def test_2_purge_copy_writes_no_residue():
    """purge_entity обычного прогноза пишет PredictionCalibrationResidue,
    копии (calibration_source="fork") — нет."""
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        lab = await _mk_lab(db, u.id)
        a = await _mk_pred(db, u.id, lab.id, slug="fork-purge-a", status=CLOSED, confidence=80,
                           calibration_source=None)
        b = await _mk_pred(db, u.id, lab.id, slug="fork-purge-b", status=CLOSED, confidence=80,
                           calibration_source="fork")
        await purge_entity(db, "prediction", a)
        await purge_entity(db, "prediction", b)

    async with AsyncSessionLocal() as db:
        residues = (await db.execute(select(Residue))).scalars().all()
        assert len(residues) == 1, "остаток только у обычного прогноза"
        assert residues[0].user_id == u.id


@pytest.mark.asyncio
async def test_3_deleted_unverified_count_ignores_copy():
    """deleted_unverified_count не включает скопированный прогноз."""
    async with AsyncSessionLocal() as db:
        u = await _mk_user(db)
        lab = await _mk_lab(db, u.id)
        b = await _mk_pred(db, u.id, lab.id, slug="fork-del-b", status=UNVERIFIED,
                           confidence=None, calibration_source="fork")
        b.deleted_at = datetime.now(timezone.utc)
        await db.commit()

    async with AsyncSessionLocal() as db:
        assert await deleted_unverified_count(db, u.id, u.id) == 0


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
