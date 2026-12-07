"""Fork of a laboratory: records and links into a new closed lab, nothing of the people around them."""
import uuid

import pytest
from sqlalchemy import func, select, update

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Link, Observation, ResearchTask
from app.models.fork import Fork, ForkItem
from app.models.social import Lab, LabMember
from app.services.fork_hash import row_hash
from app.services.fork_lab import LabForkDenied, LabGoalMissing, build_lab_manifest
from app.services.fork_runner import ForkFilesTooLarge, run_fork
from tests.test_fork_runner import _make, _mk_user


async def _lab(db, owner, *, public):
    lab = await _make(db, Lab, owner_id=owner.id, name="Кофе и сон", slug=f"fl-{uuid.uuid4().hex[:10]}",
                      description="Про сон", is_public=public, open_join=False)
    db.add(LabMember(lab_id=lab.id, user_id=owner.id, role="owner"))
    await db.flush()
    return lab


async def _rec(db, model, lab, owner, **kw):
    return await _make(db, model, user_id=owner.id, lab_id=lab.id,
                       visibility="public" if lab.is_public else "lab", **kw)


async def _link(db, owner, a_type, a, b_type, b):
    return await _make(db, Link, user_id=owner.id, from_type=a_type, from_id=a.id,
                       to_type=b_type, to_id=b.id, link_type="supports")


async def _start(db, user, lab, **kw):
    manifest = await build_lab_manifest(db, user, lab.id, **kw)
    fork = Fork(user_id=user.id, idempotency_token=uuid.uuid4().hex, source_type="lab", source_id=lab.id,
                manifest=manifest, total_items=len(manifest["items"]))
    db.add(fork)
    await db.commit()
    await db.refresh(fork)
    return fork


async def _count(db, model, *where):
    return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


@pytest.mark.asyncio
async def test_a_public_lab_becomes_my_own_closed_lab_with_records_links_and_goal():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author")
        me = await _mk_user(db, "fl-me")
        lab = await _lab(db, author, public=True)
        goal = await _rec(db, ResearchTask, lab, author)
        hyp = await _rec(db, Hypothesis, lab, author)
        obs = await _rec(db, Observation, lab, author)
        lab.goal_type, lab.goal_id = "task", goal.id
        await _link(db, author, "hypothesis", hyp, "observation", obs)
        await db.commit()

        fork = await _start(db, me, lab)
        assert await run_fork(db, fork.id) == "ready"
        fork = await db.get(Fork, fork.id, populate_existing=True)
        assert fork.root_type == "lab"
        new = await db.get(Lab, fork.root_id, populate_existing=True)
        assert (new.owner_id, new.is_public, new.open_join) == (me.id, False, False)
        assert new.id != lab.id and new.slug != lab.slug
        members = (await db.execute(select(LabMember.user_id, LabMember.role).where(LabMember.lab_id == new.id))).all()
        assert [tuple(m) for m in members] == [(me.id, "owner")]

        copies = {}
        for key, model in (("hyp", Hypothesis), ("obs", Observation), ("task", ResearchTask)):
            rows = (await db.execute(select(model).where(model.lab_id == new.id))).scalars().all()
            assert len(rows) == 1, key
            assert (rows[0].user_id, rows[0].visibility) == (me.id, "lab")
            copies[key] = rows[0]
        assert (new.goal_type, new.goal_id) == ("task", copies["task"].id)
        links = (await db.execute(select(Link).where(
            Link.from_type == "hypothesis", Link.from_id == copies["hyp"].id,
            Link.to_type == "observation", Link.to_id == copies["obs"].id))).scalars().all()
        assert len(links) == 1 and links[0].user_id == me.id

        assert await _count(db, Hypothesis, Hypothesis.lab_id == lab.id) == 1  # оригинал не тронут
        item = (await db.execute(select(ForkItem).where(
            ForkItem.fork_id == fork.id, ForkItem.entity_type == "lab"))).scalar_one()
        assert (item.entity_id, item.source_id, item.source_author_id) == (new.id, lab.id, author.id)
        assert item.origin_author_id == author.id and len(item.source_row_hash) == 64


@pytest.mark.asyncio
async def test_a_foreign_closed_lab_is_refused_and_in_my_closed_lab_the_records_of_others_stay_behind():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author2")
        me = await _mk_user(db, "fl-me2")
        member = await _mk_user(db, "fl-member2")
        theirs = await _lab(db, author, public=False)
        await _rec(db, Hypothesis, theirs, author)
        mine = await _lab(db, me, public=False)
        h_mine = await _rec(db, Hypothesis, mine, me)
        h_other = await _rec(db, Hypothesis, mine, member)
        await db.commit()

        with pytest.raises(LabForkDenied):
            await build_lab_manifest(db, me, theirs.id)

        fork = await _start(db, me, mine)
        assert fork.manifest["closed_by_others"] == 1
        assert [i["id"] for i in fork.manifest["items"]] == [h_mine.id]
        assert await run_fork(db, fork.id) == "ready"
        new_id = (await db.get(Fork, fork.id, populate_existing=True)).root_id
        assert await _count(db, Hypothesis, Hypothesis.lab_id == new_id) == 1
        assert await _count(db, ForkItem, ForkItem.fork_id == fork.id, ForkItem.source_type == "hypothesis",
                            ForkItem.source_id == h_other.id) == 0


@pytest.mark.asyncio
async def test_a_chosen_part_starts_at_the_goal_and_never_leaves_the_lab():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author3")
        me = await _mk_user(db, "fl-me3")
        lab = await _lab(db, author, public=True)
        goal = await _rec(db, ResearchTask, lab, author)
        h1 = await _rec(db, Hypothesis, lab, author)
        h2 = await _rec(db, Hypothesis, lab, author)
        await _rec(db, Hypothesis, lab, author)  # в лаборатории, но без связей
        outside = await _make(db, Hypothesis, user_id=author.id, lab_id=None, visibility="public")
        lab.goal_type, lab.goal_id = "task", goal.id
        await _link(db, author, "task", goal, "hypothesis", h1)
        await _link(db, author, "hypothesis", h1, "hypothesis", h2)
        await _link(db, author, "task", goal, "hypothesis", outside)
        await db.commit()

        near = await build_lab_manifest(db, me, lab.id, scope="chosen")
        assert {(i["type"], i["id"]) for i in near["items"]} == {("task", goal.id), ("hypothesis", h1.id)}
        far = await build_lab_manifest(db, me, lab.id, scope="chosen", everything=True)
        assert {(i["type"], i["id"]) for i in far["items"]} == {
            ("task", goal.id), ("hypothesis", h1.id), ("hypothesis", h2.id)}


@pytest.mark.asyncio
async def test_a_chosen_part_needs_a_goal_that_i_may_fork_and_the_whole_lab_does_not():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author4")
        me = await _mk_user(db, "fl-me4")
        member = await _mk_user(db, "fl-member4")
        no_goal = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, no_goal, author)
        mine = await _lab(db, me, public=False)
        foreign_goal = await _rec(db, ResearchTask, mine, member)  # закрытая цель чужой записью
        await _rec(db, Hypothesis, mine, me)
        mine.goal_type, mine.goal_id = "task", foreign_goal.id
        await db.commit()

        for lab in (no_goal, mine):
            with pytest.raises(LabGoalMissing):
                await build_lab_manifest(db, me, lab.id, scope="chosen")
            assert (await build_lab_manifest(db, me, lab.id))["items"]


@pytest.mark.asyncio
async def test_a_fork_that_fails_late_leaves_no_lab_behind(monkeypatch):
    async def boom(*a, **k):
        raise ForkFilesTooLarge(1, 0)

    monkeypatch.setattr("app.services.fork_runner.copy_files", boom)
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author5")
        me = await _mk_user(db, "fl-me5")
        lab = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, lab, author)
        await db.commit()
        fid = (await _start(db, me, lab)).id  # после отката объекты сессии сброшены: id берем заранее
        assert await run_fork(db, fid) == "failed"
        assert (await db.get(Fork, fid, populate_existing=True)).error == "files_too_large"
        assert await _count(db, Lab) == 1
        assert await _count(db, Hypothesis) == 1
        assert await _count(db, ForkItem, ForkItem.fork_id == fid) == 0


@pytest.mark.asyncio
async def test_a_lab_that_closed_after_the_manifest_fails_as_unavailable_without_a_new_lab():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author6")
        me = await _mk_user(db, "fl-me6")
        lab = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, lab, author)
        await db.commit()
        fid = (await _start(db, me, lab)).id
        await db.execute(update(Lab).where(Lab.id == lab.id).values(is_public=False))
        await db.commit()
        assert await run_fork(db, fid) == "failed"
        assert (await db.get(Fork, fid, populate_existing=True)).error == "source_unavailable"
        assert await _count(db, Lab) == 1


@pytest.mark.asyncio
async def test_the_stored_hash_follows_the_content_of_the_source_not_its_timestamps():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fl-author7")
        me = await _mk_user(db, "fl-me7")
        lab = await _lab(db, author, public=True)
        hyp = await _rec(db, Hypothesis, lab, author)
        await db.commit()
        fork = await _start(db, me, lab)
        assert await run_fork(db, fork.id) == "ready"
        item = (await db.execute(select(ForkItem).where(
            ForkItem.fork_id == fork.id, ForkItem.source_type == "hypothesis", ForkItem.source_id == hyp.id))).scalar_one()
        await db.refresh(hyp)
        assert item.source_row_hash == row_hash(hyp)

        await db.execute(update(Hypothesis).where(Hypothesis.id == hyp.id).values(updated_at=func.now()))
        await db.refresh(hyp)
        assert row_hash(hyp) == item.source_row_hash  # время не содержимое

        await db.execute(update(Hypothesis).where(Hypothesis.id == hyp.id).values(name="Другая формулировка"))
        await db.refresh(hyp)
        assert row_hash(hyp) != item.source_row_hash
