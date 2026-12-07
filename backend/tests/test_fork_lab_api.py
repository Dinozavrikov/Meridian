"""API of the laboratory fork: create, estimate and the refusals."""
import uuid

import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis
from app.models.fork import Fork
from app.models.social import Lab
from app.services.fork_runner import run_fork
from tests.test_fork_api import _login, _recorder
from tests.test_fork_lab import _lab, _rec
from tests.test_fork_runner import _make, _mk_user


def _body(lab_id, **kw):
    return {"type": "lab", "id": lab_id, "token": uuid.uuid4().hex, **kw}


@pytest.mark.asyncio
async def test_creating_a_lab_fork_queues_it_and_the_worker_builds_a_lab_with_the_chosen_name(client, monkeypatch):
    queued = _recorder(monkeypatch)
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fla-author")
        await _mk_user(db, "fla-me")
        lab = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, lab, author)
        await db.commit()
        lab_id = lab.id
    await _login(client, "fla-me")
    r = await client.post("/api/v1/forks", json=_body(lab_id, name="Мой сон"))
    assert r.status_code == 202, r.text
    j = r.json()
    assert (j["state"], j["source_type"], j["source_id"], j["total_items"]) == ("copying", "lab", lab_id, 1)
    assert queued == [j["id"]]
    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(Fork).where(Fork.id == j["id"]))).scalar_one()
        assert row.manifest["lab"] == {"name": "Мой сон", "scope": "all"}
        assert await run_fork(db, j["id"]) == "ready"
        done = (await db.execute(select(Fork).where(Fork.id == j["id"]))).scalar_one()
        new = await db.get(Lab, done.root_id)
        assert (new.name, new.is_public) == ("Мой сон", False)


@pytest.mark.asyncio
async def test_estimate_counts_the_records_and_those_of_others_that_stay_behind(client):
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fla-me2")
        member = await _mk_user(db, "fla-member2")
        mine = await _lab(db, me, public=False)
        await _rec(db, Hypothesis, mine, me)
        await _rec(db, Hypothesis, mine, member)
        await db.commit()
        lab_id = mine.id
    await _login(client, "fla-me2")
    r = await client.post("/api/v1/forks/estimate", json={"type": "lab", "id": lab_id})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["records"], j["closed_by_others"], j["fits"]) == (1, 1, True)


@pytest.mark.asyncio
async def test_a_foreign_closed_lab_is_not_found_and_a_chosen_part_without_a_goal_is_refused(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fla-author3")
        await _mk_user(db, "fla-me3")
        closed = await _lab(db, author, public=False)
        public = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, public, author)
        await db.commit()
        closed_id, public_id = closed.id, public.id
    await _login(client, "fla-me3")
    assert (await client.post("/api/v1/forks", json=_body(closed_id))).status_code == 404
    r = await client.post("/api/v1/forks", json=_body(public_id, scope="chosen"))
    assert r.status_code == 400 and r.json()["detail"] == {"code": "lab_goal"}
    assert (await client.post("/api/v1/forks", json=_body(public_id, scope="weird"))).status_code == 422


@pytest.mark.asyncio
async def test_the_name_and_the_scope_belong_to_a_lab_fork_only(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fla-author4")
        await _mk_user(db, "fla-me4")
        rec = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None)
        await db.commit()
        rec_id = rec.id
    await _login(client, "fla-me4")
    for extra in ({"name": "Что угодно"}, {"scope": "chosen"}):
        r = await client.post("/api/v1/forks", json={"type": "hypothesis", "id": rec_id,
                                                      "token": uuid.uuid4().hex, **extra})
        assert r.status_code == 400 and r.json()["detail"] == {"code": "lab_only"}, extra
