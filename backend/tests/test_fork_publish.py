"""Оценка объема до запуска и публикация копий ветки."""
import uuid

import pytest
from sqlalchemy import select

from app.api.v1 import forks as forks_api
from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.db.session import AsyncSessionLocal
from app.models.entities import EntityAttachment, Link, Observation, Prediction
from app.models.fork import ForkItem
from app.models.social import EntityComment
from app.models.user import User
from app.services import fork_files
from app.services.terms import current_terms
from tests.conftest import create_test_user
from tests.test_fork_origin_api import _http_user
from tests.test_fork_runner import _make, _new_fork, _one
from tests.test_fork_runner import run_fork
from tests.test_lab_checkpoints import _dirs, _world  # noqa: F401
from tests.test_undo import _login

SA = "cc-by-sa-4.0"


async def _user(db, name):
    return (await db.execute(select(User).where(User.username == name))).scalar_one()


@pytest.mark.asyncio
async def test_estimate_counts_what_will_be_copied(client, monkeypatch, tmp_path):
    monkeypatch.setattr(fork_files, "COMMENT_IMG_DIR", str(tmp_path))
    async with AsyncSessionLocal() as db:
        author = await _http_user(db, "fe-author")
        await _http_user(db, "fe-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        await _make(db, EntityAttachment, entity_type="observation", entity_id=src.id, user_id=author.id,
                    filename="a.txt", storage_path=f"{uuid.uuid4().hex}.txt", kind="document",
                    mime_type="text/plain", size_bytes=1000)
        for stance, size in (("confirm", 10), (None, 500)):  # без позиции у владельца — личная заметка
            name = f"{author.id}_{uuid.uuid4().hex}.png"
            (tmp_path / name).write_bytes(b"x" * size)
            await _make(db, EntityComment, entity_type="observation", entity_id=src.id, author_id=author.id,
                        parent_id=None, stance=stance, content=f"note\n/api/uploads/comments/{name}")
        await db.commit()
        body = {"type": "observation", "id": src.id}
    assert (await client.post("/api/v1/forks/estimate", json=body)).status_code == 401
    await _login(client, "fe-me")
    e = (await client.post("/api/v1/forks/estimate", json=body)).json()
    assert (e["records"], e["files"], e["bytes"], e["fits"]) == (1, 2, 1010, True)
    assert (await client.get("/api/v1/forks")).json() == []
    monkeypatch.setattr(forks_api, "FORK_MAX_BYTES", 1009)
    assert (await client.post("/api/v1/forks/estimate", json=body)).json()["fits"] is False


@pytest.mark.asyncio
async def test_publish_selected_copies_of_a_branch(client):
    w = await _world("fp-me", public=False)
    await create_test_user("fp-author")
    async with AsyncSessionLocal() as db:
        author = await _user(db, "fp-author")
        b = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        c = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        p = await _make(db, Prediction, user_id=author.id, visibility="public", lab_id=None,
                        status=sorted(CLOSED_PREDICTION_STATUSES)[0])
        a = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        for kind, rid in (("observation", b.id), ("observation", c.id), ("prediction", p.id)):
            await _make(db, Link, user_id=author.id, from_type="observation", from_id=a.id,
                        to_type=kind, to_id=rid, link_type="supports")
        me = await _user(db, "fp-me")
        await db.commit()
        fid = (await _new_fork(db, me, ("observation", a.id))).id
        await db.commit()
    await _login(client, "fp-me")
    assert (await client.get(f"/api/v1/forks/{fid}/publication")).status_code == 409
    e = (await client.post("/api/v1/forks/estimate", json={"type": "observation", "id": a.id})).json()
    assert e["records"] == 4 and "private_only" not in e
    async with AsyncSessionLocal() as db:
        assert await run_fork(db, fid) == "ready"
        copy = {}
        for key, etype, sid in (("a", "observation", a.id), ("b", "observation", b.id),
                                ("c", "observation", c.id), ("p", "prediction", p.id)):
            item = await _one(db, ForkItem, ForkItem.fork_id == fid, ForkItem.source_type == etype,
                              ForkItem.source_id == sid)
            copy[key] = (etype, item.entity_id)

    def want(key):
        return {"type": copy[key][0], "id": copy[key][1]}

    async def plan():
        items = (await client.get(f"/api/v1/forks/{fid}/publication")).json()["items"]
        return {(i["type"], i["id"]): (i["visibility"], i["blocked"]) for i in items}

    async def refused(*items):
        r = await client.post(f"/api/v1/forks/{fid}/publish", json={"items": list(items)})
        assert r.status_code == 409, r.text
        return r.json()["detail"]["code"]

    async def move_to_lab(key):
        async with AsyncSessionLocal() as db:
            row = await db.get(Observation, copy[key][1])
            row.visibility, row.lab_id = "lab", w.lab_id
            await db.commit()

    seen = await plan()
    assert len(seen) == 4 and set(seen.values()) == {("private", None)}
    assert await refused({"type": "observation", "id": a.id}) == "not_in_branch"

    single = await client.put(f"/api/v1/observation/{copy['b'][1]}/visibility", json={"visibility": "public"})
    assert single.status_code == 200, single.text
    assert (await plan())[copy["b"]] == ("public", None)

    await move_to_lab("c")
    assert (await plan())[copy["c"]][1] == "in_lab"
    assert await refused(want("a"), want("c")) == "in_lab"
    assert (await plan())[copy["a"]][0] == "private"

    ok = await client.post(f"/api/v1/forks/{fid}/publish", json={"items": [want("a"), want("p")]})
    assert ok.json() == {"published": 2}, ok.text
    again = await client.post(f"/api/v1/forks/{fid}/publish", json={"items": [want("a")]})
    assert again.json() == {"published": 0}
    async with AsyncSessionLocal() as db:
        assert await current_terms(db, "observation", copy["a"][1]) == SA
        assert await current_terms(db, "observation", copy["b"][1]) == SA
        assert (await db.get(Observation, copy["c"][1])).visibility == "lab"
    items = (await client.get(f"/api/v1/forks/{fid}/publication")).json()["items"]
    assert {i["type"] for i in items if i["irreversible"]} == {"prediction"}
    back = await client.put(f"/api/v1/prediction/{copy['p'][1]}/visibility", json={"visibility": "private"})
    assert back.status_code == 400, back.text
    await _login(client, "fp-author")
    original = await client.put(f"/api/v1/prediction/{p.id}/visibility", json={"visibility": "private"})
    assert original.status_code == 400, original.text
    assert (await client.get(f"/api/v1/forks/{fid}/publication")).status_code == 404


@pytest.mark.asyncio
async def test_closed_discussion_is_not_carried_into_a_copy():
    async with AsyncSessionLocal() as db:
        me = await _http_user(db, "fl-me")
        other = await _http_user(db, "fl-other")

        async def note(rec, who, text):
            await _make(db, EntityComment, entity_type="observation", entity_id=rec.id, author_id=who.id,
                        parent_id=None, stance="confirm", content=text)

        closed = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None)
        await note(closed, me, "mine")
        await note(closed, other, "theirs")
        opened = await _make(db, Observation, user_id=other.id, visibility="public", lab_id=None)
        await note(opened, other, "open")
        await db.commit()

        async def branch(rec_id):
            fid = (await _new_fork(db, me, ("observation", rec_id))).id
            await db.commit()
            assert await run_fork(db, fid) == "ready"
            return (await _one(db, ForkItem, ForkItem.fork_id == fid, ForkItem.source_type == "observation",
                               ForkItem.source_id == rec_id)).entity_id

        async def texts(rid):
            rows = await db.execute(select(EntityComment.content).where(
                EntityComment.entity_type == "observation", EntityComment.entity_id == rid))
            return sorted(rows.scalars().all())

        assert await texts(await branch(closed.id)) == ["mine"]
        first = await branch(opened.id)
        assert await texts(await branch(first)) == ["open"]
