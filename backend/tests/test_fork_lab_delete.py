"""Deleting a laboratory branch: the copies go to the trash and the lab goes with them, unless people joined it."""
import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, ResearchTask
from app.models.fork import Fork, ForkItem
from app.models.social import Lab, LabMember
from app.services.fork_delete import delete_fork
from app.services.fork_runner import run_fork
from tests.test_fork_api import _login
from tests.test_fork_lab import _count, _lab, _rec, _start
from tests.test_fork_runner import _mk_user


async def _forked(db):
    author = await _mk_user(db, "fd-author")
    me = await _mk_user(db, "fd-me")
    lab = await _lab(db, author, public=True)
    hyp = await _rec(db, Hypothesis, lab, author)
    task = await _rec(db, ResearchTask, lab, author)
    lab.goal_type, lab.goal_id = "task", task.id
    await db.commit()
    fid = (await _start(db, me, lab)).id
    assert await run_fork(db, fid) == "ready"
    return me, lab.id, fid


async def _mine(db, model, me):
    rows = (await db.execute(select(model).where(model.user_id == me.id))).scalars().all()
    assert len(rows) == 1
    await db.refresh(rows[0])
    return rows[0]


@pytest.mark.asyncio
async def test_deleting_a_lab_branch_trashes_the_copies_and_removes_the_lab():
    async with AsyncSessionLocal() as db:
        me, src_lab_id, fid = await _forked(db)
        fork = await db.get(Fork, fid, populate_existing=True)
        new_id = fork.root_id
        res = await delete_fork(db, me, fork)
        assert (res.deleted, res.skipped, res.lab) == (2, 0, "deleted")
        assert await db.get(Lab, new_id) is None
        for model in (Hypothesis, ResearchTask):
            row = await _mine(db, model, me)
            assert row.deleted_at is not None and row.lab_id is None and row.visibility == "private"
        assert await _count(db, ForkItem, ForkItem.entity_type == "lab") == 0
        assert await _count(db, Hypothesis, Hypothesis.lab_id == src_lab_id, Hypothesis.deleted_at.is_(None)) == 1


@pytest.mark.asyncio
async def test_a_lab_branch_with_other_people_keeps_its_lab_and_its_goal():
    async with AsyncSessionLocal() as db:
        me, _, fid = await _forked(db)
        other = await _mk_user(db, "fd-other")
        new_id = (await db.get(Fork, fid, populate_existing=True)).root_id
        db.add(LabMember(lab_id=new_id, user_id=other.id, role="member"))
        await db.commit()
        fork = await db.get(Fork, fid, populate_existing=True)
        res = await delete_fork(db, me, fork)
        assert (res.deleted, res.skipped, res.lab) == (1, 1, "kept")
        assert await db.get(Lab, new_id) is not None
        assert (await _mine(db, Hypothesis, me)).deleted_at is not None
        assert (await _mine(db, ResearchTask, me)).deleted_at is None  # цель остается целью


@pytest.mark.asyncio
async def test_the_api_reports_what_happened_to_the_lab(client):
    async with AsyncSessionLocal() as db:
        _, _, fid = await _forked(db)
    await _login(client, "fd-me")
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["deleted"], j["skipped"], j["lab"]) == (2, 0, "deleted")


@pytest.mark.asyncio
async def test_deleting_a_forked_lab_by_hand_leaves_no_origin_row(client):
    async with AsyncSessionLocal() as db:
        _, _, fid = await _forked(db)
        new_id = (await db.get(Fork, fid, populate_existing=True)).root_id
        assert await _count(db, ForkItem, ForkItem.entity_type == "lab") == 1
    await _login(client, "fd-me")
    r = await client.delete(f"/api/v1/labs/{new_id}")
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        assert await _count(db, ForkItem, ForkItem.entity_type == "lab") == 0
