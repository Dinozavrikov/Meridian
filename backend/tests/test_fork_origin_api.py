"""Происхождение копии для страницы записи: атрибуция, чужой уровень, права."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Prediction
from app.models.fork import ForkItem
from app.models.user import User
from app.services.fork_runner import run_fork
from tests.conftest import create_test_user
from tests.test_fork_runner import _make, _new_fork, _one
from tests.test_undo import _login


async def _http_user(db, name):
    await create_test_user(name)
    return (await db.execute(select(User).where(User.username == name))).scalar_one()


async def _copy(db, user, etype, eid):
    fid = (await _new_fork(db, user, (etype, eid))).id
    assert await run_fork(db, fid) == "ready"
    item = await _one(db, ForkItem, ForkItem.fork_id == fid, ForkItem.source_type == etype,
                      ForkItem.source_id == eid)
    return fid, item.entity_id


@pytest.mark.asyncio
async def test_origin_attribution_level_and_rights(client):
    async with AsyncSessionLocal() as db:
        author = await _http_user(db, "fo-author")
        me = await _http_user(db, "fo-me")
        third = await _http_user(db, "fo-third")
        await db.commit()
        src = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None, maturity=3)
        await db.commit()
        src_id, status, title = src.id, src.status, src.name
        fid, mine = await _copy(db, me, "hypothesis", src_id)
    url = f"/api/v1/forks/origin/hypothesis/{mine}"

    assert (await client.get(url)).status_code == 403
    await _login(client, "fo-me")
    made = (await client.get(f"/api/v1/forks/{fid}")).json()
    assert (made["root_type"], made["root_id"]) == ("hypothesis", mine)
    assert (made["source_type"], made["source_id"]) == ("hypothesis", src_id)
    o = (await client.get(url)).json()
    assert o["fork_id"] == fid and o["from_own"] is False and o["closed_before_fork"] is False
    assert o["author"]["username"] == "fo-author" == o["source_author"]["username"]
    assert o["source"] == {"type": "hypothesis", "id": src_id, "title": title}
    assert o["terms_url"].startswith("https://creativecommons.org/")
    assert (o["inherited"]["maturity"], o["inherited"]["status"]) == (3, status)
    assert (await client.get(f"/api/v1/forks/origin/hypothesis/{src_id}")).json() is None

    async with AsyncSessionLocal() as db:
        copy = await db.get(Hypothesis, mine)
        copy.visibility = "public"
        await db.commit()
        third = (await db.execute(select(User).where(User.username == "fo-third"))).scalar_one()
        _, theirs = await _copy(db, third, "hypothesis", mine)
        source = await db.get(Hypothesis, src_id)
        source.visibility = "private"
        await db.commit()

    client.cookies.clear()
    seen = (await client.get(url)).json()
    assert seen["fork_id"] is None and seen["source"] is None and seen["author"]["username"] == "fo-author"
    await _login(client, "fo-third")
    chain = (await client.get(f"/api/v1/forks/origin/hypothesis/{theirs}")).json()
    assert (chain["author"]["username"], chain["source_author"]["username"]) == ("fo-author", "fo-me")

    async with AsyncSessionLocal() as db:
        source = await db.get(Hypothesis, src_id)
        source.visibility = "public"
        source.deleted_at = datetime.now(timezone.utc)
        await db.commit()
    await _login(client, "fo-me")
    assert (await client.get(url)).json()["source"] is None


@pytest.mark.asyncio
async def test_origin_of_a_prediction_closed_by_someone_else(client):
    async with AsyncSessionLocal() as db:
        author = await _http_user(db, "fo-p-author")
        me = await _http_user(db, "fo-p-me")
        src = await _make(db, Prediction, user_id=author.id, visibility="public", lab_id=None,
                          status=sorted(CLOSED_PREDICTION_STATUSES)[0])
        await db.commit()
        _, mine = await _copy(db, me, "prediction", src.id)
    await _login(client, "fo-p-me")
    o = (await client.get(f"/api/v1/forks/origin/prediction/{mine}")).json()
    assert o["closed_before_fork"] is True and o["inherited"] is None
