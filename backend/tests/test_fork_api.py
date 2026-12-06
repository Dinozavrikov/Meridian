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
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.models.fork import FORK_STATES, Fork, ForkItem
import datetime as dt
import uuid
import sqlalchemy as sa
from sqlalchemy import select
from app.models.entities import (
    EntityEmbedding, EntityStage, EntityTag, Hypothesis, Link, Observation, Prediction,
    ResearchTask, SourceDocument, Tag, TaskScale, TaskScaleHypothesis,
)
from app.models.fork import Fork, ForkItem
from app.models.personal_core_assignment import PersonalCoreAssignment
from app.models.i18n import ContentTranslation
from app.models.social import EntityComment, UserCommentSeen
from app.services.fork_copy import ForkSourceDenied, copy_records
import os
from app.models.entities import EntityAttachment, EntityAttachmentVersion, EntityImage
from app.services import attachment_storage as att_storage
from app.services import image_processing as img
from app.services.fork_files import ForkFilesTooLarge, copy_files, discard_files
from datetime import timedelta
from sqlalchemy import update
from app.services import fork_runner
from app.services.fork_graph import build_manifest
from app.services.fork_runner import run_fork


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


def _fill(col):
    t = col.type
    if isinstance(t, sa.DateTime):
        return dt.datetime.now(dt.timezone.utc) if t.timezone else dt.datetime.now()
    if isinstance(t, sa.Date):
        return dt.date.today()
    if isinstance(t, sa.Boolean):
        return False
    if isinstance(t, sa.Integer):
        return 1
    if isinstance(t, (sa.Float, sa.Numeric)):
        return 0.5
    if isinstance(t, sa.JSON):
        return {}
    if hasattr(t, "dim"):
        return [0.1] * t.dim
    if isinstance(t, sa.ARRAY):
        return [0.1]
    return "x"


async def _make(db, model, **given):
    vals = dict(given)
    for col in model.__table__.columns:
        if col.name in vals or col.primary_key:
            continue
        has_value = col.default is not None and getattr(col.default, 'arg', None) != ''
        if col.nullable or has_value or col.server_default is not None:
            continue
        if col.foreign_keys:
            raise AssertionError(f"{model.__name__}.{col.name} is a foreign key, pass it explicitly")
        vals[col.name] = f"s-{uuid.uuid4().hex[:12]}" if col.name == "slug" else _fill(col)
    row = model(**vals)
    db.add(row)
    await db.flush()
    return row


async def _count(db, model, *where):
    return (await db.execute(select(sa.func.count()).select_from(model).where(*where))).scalar_one()


async def _one(db, model, *where):
    rows = (await db.execute(select(model).where(*where))).scalars().all()
    assert len(rows) == 1, (model.__name__, len(rows))
    return rows[0]


def _dirs(monkeypatch, tmp_path):
    a, i = tmp_path / "att", tmp_path / "img"
    a.mkdir()
    i.mkdir()
    monkeypatch.setattr(att_storage, "ATTACHMENTS_DIR", str(a))
    monkeypatch.setattr(img, "IMAGES_DIR", str(i))
    return a, i


async def _pub(db, author):
    return await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)


async def _state(fid):
    async with AsyncSessionLocal() as s:
        return (await s.execute(select(Fork.state, Fork.error).where(Fork.id == fid))).one()


async def _copies(user_id):
    async with AsyncSessionLocal() as s:
        return await _count(s, Observation, Observation.user_id == user_id)


from tests.test_lab_signal import _login

from app.api.v1 import forks as forks_api
from app.services import fork_graph
from app.services.fork_runner import run_fork


async def _setup(prefix="fa"):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, f"{prefix}-author")
        me = await _mk_user(db, f"{prefix}-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        out = (author.id, me.id, src.id)
        await db.commit()
    return out


def _body(src_id, token="tok-00000001", **kw):
    return {"type": "observation", "id": src_id, "token": token, **kw}


async def _rows(model, *where):
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(model).where(*where))).scalars().all()


def _recorder(monkeypatch):
    queued = []

    async def fake(fork_id):
        queued.append(fork_id)

    monkeypatch.setattr(forks_api, "enqueue_fork", fake)
    return queued


async def _obs_row(**kw):
    async with AsyncSessionLocal() as db:
        row = await _make(db, Observation, lab_id=None, **kw)
        rid = row.id
        await db.commit()
    return rid


async def _link_rows(owner_id, pairs):
    async with AsyncSessionLocal() as db:
        for a, b in pairs:
            await _make(db, Link, user_id=owner_id, from_type="observation", from_id=a,
                        to_type="observation", to_id=b, link_type="supports")
        await db.commit()


@pytest.mark.asyncio
async def test_create_fork_returns_copying_and_enqueues(client, monkeypatch, tmp_path):
    queued = _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    await _login(client, "fa-me")
    r = await client.post("/api/v1/forks", json=_body(src_id))
    assert r.status_code == 202, r.text
    j = r.json()
    assert (j["state"], j["total_items"], j["done_items"], j["error"]) == ("copying", 1, 0, None)
    assert (j["source_type"], j["source_id"], j["root_type"], j["root_id"]) == ("observation", src_id, None, None)
    assert queued == [j["id"]]
    (row,) = await _rows(Fork, Fork.id == j["id"])
    assert row.user_id == me_id and row.manifest["root"] == {"type": "observation", "id": src_id}
    assert [i["id"] for i in row.manifest["items"]] == [src_id]


@pytest.mark.asyncio
async def test_same_token_returns_the_same_fork_and_is_private_to_the_user(client, monkeypatch, tmp_path):
    queued = _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    other_src = await _obs_row(user_id=author_id, visibility="public")
    await _login(client, "fa-me")
    first = (await client.post("/api/v1/forks", json=_body(src_id))).json()
    again = await client.post("/api/v1/forks", json=_body(src_id))
    assert again.json()["id"] == first["id"] and queued == [first["id"]]
    assert len(await _rows(Fork, Fork.user_id == me_id)) == 1
    clash = await client.post("/api/v1/forks", json=_body(other_src))
    assert clash.status_code == 409
    await _login(client, "fa-author")
    mine = (await client.post("/api/v1/forks", json=_body(src_id))).json()
    assert mine["id"] != first["id"]
    assert (await _rows(Fork, Fork.id == mine["id"]))[0].user_id == author_id


@pytest.mark.asyncio
async def test_inaccessible_or_invalid_sources_are_not_found_and_leave_nothing(client, monkeypatch, tmp_path):
    _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    private = await _obs_row(user_id=author_id, visibility="private")
    gone = await _obs_row(user_id=author_id, visibility="public", deleted_at=_fill(Observation.__table__.c.deleted_at))
    await _login(client, "fa-me")
    for i, bad in enumerate([_body(private), _body(gone), {"type": "nonsense", "id": 1, "token": "tok-99999999"},
                             _body(999999)]):
        bad["token"] = f"tok-bad-{i:04d}"
        assert (await client.post("/api/v1/forks", json=bad)).status_code == 404
    assert (await client.post("/api/v1/forks", json=_body(src_id, token="x"))).status_code == 422
    assert await _rows(Fork) == []


@pytest.mark.asyncio
async def test_far_records_unreachable_picks_and_size_limit(client, monkeypatch, tmp_path):
    _recorder(monkeypatch)
    author_id, me_id, a = await _setup()
    b = await _obs_row(user_id=author_id, visibility="public")
    c = await _obs_row(user_id=author_id, visibility="public")
    island = await _obs_row(user_id=author_id, visibility="public")
    await _link_rows(author_id, [(a, b), (b, c)])
    await _login(client, "fa-me")
    plain = await client.post("/api/v1/forks", json=_body(a, token="tok-plain-01"))
    assert plain.json()["total_items"] == 2
    far = await client.post("/api/v1/forks", json=_body(a, token="tok-far-0001", extra=[{"type": "observation", "id": c}]))
    assert far.status_code == 202 and far.json()["total_items"] == 3
    lost = await client.post("/api/v1/forks", json=_body(a, token="tok-lost-001", extra=[{"type": "observation", "id": island}]))
    assert lost.status_code == 400
    monkeypatch.setattr(fork_graph, "FORK_MAX_ITEMS", 1)
    big = await client.post("/api/v1/forks", json=_body(a, token="tok-big-0001"))
    assert big.status_code == 413


@pytest.mark.asyncio
async def test_hourly_limit_applies_to_new_forks_but_not_to_repeats(client, monkeypatch, tmp_path):
    _recorder(monkeypatch)
    monkeypatch.setattr(forks_api, "FORK_MAX_PER_HOUR", 2)
    author_id, me_id, src_id = await _setup()
    await _login(client, "fa-me")
    first = await client.post("/api/v1/forks", json=_body(src_id, token="tok-limit-01"))
    assert first.status_code == 202
    assert (await client.post("/api/v1/forks", json=_body(src_id, token="tok-limit-02"))).status_code == 202
    assert (await client.post("/api/v1/forks", json=_body(src_id, token="tok-limit-03"))).status_code == 429
    repeat = await client.post("/api/v1/forks", json=_body(src_id, token="tok-limit-01"))
    assert repeat.status_code == 202 and repeat.json()["id"] == first.json()["id"]
    assert len(await _rows(Fork, Fork.user_id == me_id)) == 2


@pytest.mark.asyncio
async def test_forks_are_visible_and_cancellable_only_by_their_owner(client, monkeypatch, tmp_path):
    _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    await _login(client, "fa-me")
    fid = (await client.post("/api/v1/forks", json=_body(src_id))).json()["id"]
    assert (await client.get(f"/api/v1/forks/{fid}")).status_code == 200
    assert [f["id"] for f in (await client.get("/api/v1/forks")).json()] == [fid]
    await _login(client, "fa-author")
    assert (await client.get(f"/api/v1/forks/{fid}")).status_code == 404
    assert (await client.post(f"/api/v1/forks/{fid}/cancel")).status_code == 404
    assert (await client.get("/api/v1/forks")).json() == []
    assert (await _state(fid))[0] == "copying"


@pytest.mark.asyncio
async def test_cancel_only_works_while_copying_and_stops_the_executor(client, monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    await _login(client, "fa-me")
    f1 = (await client.post("/api/v1/forks", json=_body(src_id, token="tok-cancel-1"))).json()["id"]
    f2 = (await client.post("/api/v1/forks", json=_body(src_id, token="tok-cancel-2"))).json()["id"]
    f3 = (await client.post("/api/v1/forks", json=_body(src_id, token="tok-cancel-3"))).json()["id"]
    async with AsyncSessionLocal() as db:
        await db.execute(update(Fork).where(Fork.id == f2).values(state="ready"))
        await db.execute(update(Fork).where(Fork.id == f3).values(state="failed", error="internal"))
        await db.commit()
    r = await client.post(f"/api/v1/forks/{f1}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["finished_at"] is not None
    assert (await client.post(f"/api/v1/forks/{f1}/cancel")).status_code == 200
    assert (await client.post(f"/api/v1/forks/{f2}/cancel")).status_code == 409
    assert (await client.post(f"/api/v1/forks/{f3}/cancel")).status_code == 409
    assert (await _state(f2))[0] == "ready" and (await _state(f3))[0] == "failed"
    async with AsyncSessionLocal() as db:
        assert await run_fork(db, f1) == "cancelled"
    assert await _copies(me_id) == 0


@pytest.mark.asyncio
async def test_preview_lists_accessible_neighbours_with_titles(client, monkeypatch, tmp_path):
    author_id, me_id, a = await _setup()
    b = await _obs_row(user_id=author_id, visibility="public", title="Title-b")
    hidden = await _obs_row(user_id=author_id, visibility="private", title="Title-hidden")
    private_root = await _obs_row(user_id=author_id, visibility="private")
    await _link_rows(author_id, [(a, b), (a, hidden)])
    assert (await client.get(f"/api/v1/forks/preview?type=observation&id={a}")).status_code in (401, 403)
    assert (await client.post("/api/v1/forks", json=_body(a))).status_code in (401, 403)
    await _login(client, "fa-me")
    r = await client.get(f"/api/v1/forks/preview?type=observation&id={a}")
    assert r.status_code == 200 and r.json() == [{"type": "observation", "id": b, "title": "Title-b"}]
    assert (await client.get(f"/api/v1/forks/preview?type=observation&id={private_root}")).status_code == 404
    assert (await client.get("/api/v1/forks/preview?type=nonsense&id=1")).status_code == 404


@pytest.mark.asyncio
async def test_fork_runs_end_to_end_through_the_api(client, monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    _recorder(monkeypatch)
    author_id, me_id, src_id = await _setup()
    await _login(client, "fa-me")
    fid = (await client.post("/api/v1/forks", json=_body(src_id))).json()["id"]
    async with AsyncSessionLocal() as db:
        assert await run_fork(db, fid) == "ready"
    j = (await client.get(f"/api/v1/forks/{fid}")).json()
    assert (j["state"], j["done_items"], j["total_items"], j["error"]) == ("ready", 1, 1, None)
    assert j["finished_at"] is not None and await _copies(me_id) == 1


@pytest.mark.asyncio
async def test_everything_takes_the_whole_chain_and_says_when_it_does_not_fit(client, monkeypatch, tmp_path):
    _recorder(monkeypatch)
    author_id, _, a = await _setup()
    b, c, d = [await _obs_row(user_id=author_id, visibility="public") for _ in range(3)]
    await _link_rows(author_id, [(a, b), (b, c), (c, d)])
    await _login(client, "fa-me")
    url, body = "/api/v1/forks/estimate", {"type": "observation", "id": a}
    near = (await client.post(url, json=body)).json()
    whole = (await client.post(url, json={**body, "everything": True})).json()
    assert (near["records"], whole["records"], whole["fits"]) == (2, 4, True)
    made = await client.post("/api/v1/forks", json=_body(a, token="tok-all-0001", everything=True))
    assert made.status_code == 202 and made.json()["total_items"] == 4
    monkeypatch.setattr(fork_graph, "FORK_MAX_ITEMS", 2)
    over = await client.post(url, json={**body, "everything": True})
    assert over.status_code == 200, over.text
    assert (over.json()["records"], over.json()["max_records"], over.json()["fits"]) == (4, 2, False)
    assert (await client.post("/api/v1/forks", json=_body(a, token="tok-all-0002", everything=True))).status_code == 413
