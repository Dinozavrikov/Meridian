"""Picker inside a laboratory and the origin of a laboratory copy."""
import pytest
from fastapi import HTTPException

from app.api.v1.forks import _lab_for_origin
from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Link, ResearchTask
from app.services.fork_graph import preview_neighbors
from tests.test_fork_lab import _lab, _rec
from tests.test_fork_runner import _make, _mk_user


@pytest.mark.asyncio
async def test_preview_inside_a_lab_shows_only_the_records_of_that_lab():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "flp-author")
        me = await _mk_user(db, "flp-me")
        lab = await _lab(db, author, public=True)
        goal = await _rec(db, ResearchTask, lab, author)
        hyp = await _rec(db, Hypothesis, lab, author)
        await _make(db, Link, user_id=author.id, from_type="task", from_id=goal.id,
                    to_type="hypothesis", to_id=hyp.id, link_type="supports")
        await db.commit()
        gid, hid, lid = goal.id, hyp.id, lab.id
        got = await preview_neighbors(db, me, ("task", gid), lid)
        assert [(n["type"], n["id"]) for n in got] == [("hypothesis", hid)]
        assert await preview_neighbors(db, me, ("task", gid), lid + 100000) == []
        assert [(n["type"], n["id"]) for n in await preview_neighbors(db, me, ("task", gid))] == [("hypothesis", hid)]


@pytest.mark.asyncio
async def test_origin_of_a_lab_is_visible_to_whoever_may_see_the_lab():
    async with AsyncSessionLocal() as db:
        owner = await _mk_user(db, "flo-owner")
        stranger = await _mk_user(db, "flo-stranger")
        pub = await _lab(db, owner, public=True)
        closed = await _lab(db, owner, public=False)
        await db.commit()
        assert await _lab_for_origin(db, pub.id, stranger.id) == owner.id
        assert await _lab_for_origin(db, pub.id, None) == owner.id
        assert await _lab_for_origin(db, closed.id, owner.id) == owner.id
        for viewer in (stranger.id, None):
            with pytest.raises(HTTPException) as e:
                await _lab_for_origin(db, closed.id, viewer)
            assert e.value.status_code == 404
        with pytest.raises(HTTPException):
            await _lab_for_origin(db, 10**9, owner.id)
