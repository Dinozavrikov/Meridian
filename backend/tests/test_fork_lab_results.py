"""Results of a laboratory in a lab fork: who may take them, what follows them, what happens on delete."""
import uuid

import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Link, ResearchTask, Result, ResultSourceLink, SourceDocument
from app.models.fork import Fork, ForkItem
from app.models.social import LabMember
from app.services.fork_delete import delete_fork
from app.services.fork_runner import run_fork
from tests.test_fork_lab import _count, _lab, _rec, _start
from tests.test_fork_runner import _make, _mk_user


async def _result(db, lab, owner, title, **kw):
    return await _make(db, Result, user_id=owner.id, lab_id=lab.id, title=title, body=f"Текст: {title}",
                       slug=f"r-{uuid.uuid4().hex[:12]}", visibility=kw.pop("visibility", "lab"), **kw)


async def _new_lab_id(db, fid):
    return (await db.get(Fork, fid, populate_existing=True)).root_id


@pytest.mark.asyncio
async def test_results_follow_the_rule_of_a_stranger_and_take_links_and_sources_with_them():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "flr-author")
        me = await _mk_user(db, "flr-me")
        lab = await _lab(db, author, public=True)
        hyp = await _rec(db, Hypothesis, lab, author)
        doc = await _make(db, SourceDocument, entity_type="hypothesis", entity_id=hyp.id, user_id=author.id)
        shown = await _result(db, lab, author, "Итог опубликован", is_published=True)
        await _result(db, lab, author, "Личный черновик", visibility="private")
        await _result(db, lab, author, "Черновик для участников")
        await _make(db, Link, user_id=author.id, from_type="result", from_id=shown.id,
                    to_type="hypothesis", to_id=hyp.id, link_type="supports")
        await _make(db, ResultSourceLink, result_id=shown.id, source_document_id=doc.id)
        await db.commit()
        shown_id, hyp_id = shown.id, hyp.id

        fork = await _start(db, me, lab)
        assert fork.manifest["results"] == [shown_id] and fork.manifest["closed_by_others"] == 2
        fid = fork.id
        assert await run_fork(db, fid) == "ready"
        new_id = await _new_lab_id(db, fid)

        (copy,) = (await db.execute(select(Result).where(Result.lab_id == new_id))).scalars().all()
        assert (copy.user_id, copy.visibility, copy.is_published) == (me.id, "lab", False)
        assert (copy.title, copy.body) == ("Итог опубликован", "Текст: Итог опубликован")
        assert copy.id != shown_id and copy.slug != shown.slug
        (hyp_copy,) = (await db.execute(select(Hypothesis).where(Hypothesis.lab_id == new_id))).scalars().all()
        links = (await db.execute(select(Link).where(Link.from_type == "result", Link.from_id == copy.id))).scalars().all()
        assert [(l.to_type, l.to_id, l.user_id) for l in links] == [("hypothesis", hyp_copy.id, me.id)]
        doc_copy = (await db.execute(select(SourceDocument).where(
            SourceDocument.entity_type == "hypothesis", SourceDocument.entity_id == hyp_copy.id))).scalar_one()
        cited = (await db.execute(select(ResultSourceLink).where(ResultSourceLink.result_id == copy.id))).scalars().all()
        assert [c.source_document_id for c in cited] == [doc_copy.id] and doc_copy.id != doc.id
        item = (await db.execute(select(ForkItem).where(
            ForkItem.fork_id == fid, ForkItem.entity_type == "result"))).scalar_one()
        assert (item.entity_id, item.source_id, item.source_author_id) == (copy.id, shown_id, author.id)
        assert len(item.source_row_hash) == 64
        assert await _count(db, Result, Result.lab_id == lab.id) == 3  # оригинал не тронут
        assert hyp_id != hyp_copy.id


@pytest.mark.asyncio
async def test_in_my_closed_lab_i_take_my_results_and_public_ones_but_not_a_members_published_draft():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "flr-me2")
        member = await _mk_user(db, "flr-member2")
        lab = await _lab(db, me, public=False)
        await _rec(db, Hypothesis, lab, me)
        await _result(db, lab, member, "A чужой опубликованный", is_published=True)  # лаборатория закрыта: посторонний не читает
        await _result(db, lab, member, "B чужой публичный", visibility="public")
        await _result(db, lab, me, "C мой личный", visibility="private")
        await _result(db, lab, member, "D чужой личный", visibility="private")
        await db.commit()
        fork = await _start(db, me, lab)
        assert fork.manifest["closed_by_others"] == 2
        fid = fork.id
        assert await run_fork(db, fid) == "ready"
        new_id = await _new_lab_id(db, fid)
        titles = set((await db.execute(select(Result.title).where(Result.lab_id == new_id))).scalars().all())
        assert titles == {"B чужой публичный", "C мой личный"}


@pytest.mark.asyncio
async def test_a_chosen_part_takes_no_results():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "flr-author3")
        me = await _mk_user(db, "flr-me3")
        lab = await _lab(db, author, public=True)
        goal = await _rec(db, ResearchTask, lab, author)
        hyp = await _rec(db, Hypothesis, lab, author)
        lab.goal_type, lab.goal_id = "task", goal.id
        await _make(db, Link, user_id=author.id, from_type="task", from_id=goal.id,
                    to_type="hypothesis", to_id=hyp.id, link_type="supports")
        await _result(db, lab, author, "Итог", is_published=True)
        await db.commit()
        fork = await _start(db, me, lab, scope="chosen")
        assert fork.manifest["results"] == []
        fid = fork.id
        assert await run_fork(db, fid) == "ready"
        assert await _count(db, Result, Result.lab_id == await _new_lab_id(db, fid)) == 0


async def _forked_with_result(db):
    author = await _mk_user(db, "flr-author4")
    me = await _mk_user(db, "flr-me4")
    lab = await _lab(db, author, public=True)
    await _rec(db, Hypothesis, lab, author)
    await _result(db, lab, author, "Итог", is_published=True)
    await db.commit()
    fid = (await _start(db, me, lab)).id
    assert await run_fork(db, fid) == "ready"
    return me, fid


@pytest.mark.asyncio
async def test_deleting_the_branch_takes_the_result_copies_and_their_origin_rows_with_the_lab():
    async with AsyncSessionLocal() as db:
        me, fid = await _forked_with_result(db)
        fork = await db.get(Fork, fid, populate_existing=True)
        res = await delete_fork(db, me, fork)
        assert res.lab == "deleted"
        assert await _count(db, Result) == 1  # остался только оригинал
        assert await _count(db, ForkItem, ForkItem.entity_type == "result") == 0


@pytest.mark.asyncio
async def test_a_lab_that_stays_keeps_the_result_copies():
    async with AsyncSessionLocal() as db:
        me, fid = await _forked_with_result(db)
        other = await _mk_user(db, "flr-other4")
        new_id = await _new_lab_id(db, fid)
        db.add(LabMember(lab_id=new_id, user_id=other.id, role="member"))
        await db.commit()
        fork = await db.get(Fork, fid, populate_existing=True)
        res = await delete_fork(db, me, fork)
        assert res.lab == "kept"
        assert await _count(db, Result) == 2
        assert await _count(db, ForkItem, ForkItem.entity_type == "result") == 1
