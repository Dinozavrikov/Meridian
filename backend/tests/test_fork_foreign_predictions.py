"""Закрытый прогноз в окружении гипотезы приходит закрытым: чужой результат виден, но сигнал не растет."""
import pytest

from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Prediction
from app.models.fork import ForkItem
from app.services.fork_runner import run_fork
from tests.test_fork_publish import Link
from tests.test_fork_runner import _make, _mk_user, _new_fork, _one

CLOSED = CLOSED_PREDICTION_STATUSES[0]


async def _closed_prediction(db, owner, hyp):
    p = await _make(db, Prediction, user_id=owner.id, visibility="public", lab_id=None, status=CLOSED,
                    result_notes="Сбылось", signal_contribution=1.0, confidence=70)
    await _make(db, Link, user_id=owner.id, from_type="hypothesis", from_id=hyp.id,
                to_type="prediction", to_id=p.id, link_type="supports")
    return p


async def _copy_of(db, user, hyp):
    fid = (await _new_fork(db, user, ("hypothesis", hyp.id))).id
    assert await run_fork(db, fid) == "ready"
    item = await _one(db, ForkItem, ForkItem.fork_id == fid, ForkItem.source_type == "prediction")
    return item, await db.get(Prediction, item.entity_id, populate_existing=True)


@pytest.mark.asyncio
async def test_a_foreign_closed_prediction_keeps_its_result_but_adds_nothing_to_my_signal():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fp3-author")
        me = await _mk_user(db, "fp3-me")
        hyp = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None)
        await _closed_prediction(db, author, hyp)
        await db.commit()
        item, copy = await _copy_of(db, me, hyp)
        assert (copy.status, copy.result_notes, copy.signal_contribution) == (CLOSED, "Сбылось", 0.0)
        assert item.inherited == {"closed": True}


@pytest.mark.asyncio
async def test_an_own_prediction_keeps_its_result_and_contribution_in_a_branch_of_the_own_hypothesis():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fp3-own")
        hyp = await _make(db, Hypothesis, user_id=me.id, visibility="private", lab_id=None)
        await _closed_prediction(db, me, hyp)
        await db.commit()
        _, copy = await _copy_of(db, me, hyp)
        assert (copy.status, copy.result_notes, copy.signal_contribution) == (CLOSED, "Сбылось", 1.0)
