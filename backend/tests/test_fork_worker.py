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


async def _fork(db, user):
    return await _make(db, Fork, user_id=user.id, idempotency_token=uuid.uuid4().hex)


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


async def _attach(db, owner, rec, data=b"hello", ext="txt", **kw):
    name = att_storage.save_attachment_file(data, ext)
    return await _make(db, EntityAttachment, user_id=owner.id, entity_type="observation", entity_id=rec.id,
                       kind="document", filename=f"f.{ext}", storage_path=name, mime_type="text/plain",
                       size_bytes=len(data), **kw)


async def _pub(db, author):
    return await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)


async def _new_fork(db, me, root, **kw):
    manifest = await build_manifest(db, me, root)
    return await _make(db, Fork, user_id=me.id, idempotency_token=uuid.uuid4().hex,
                       source_type=root[0], source_id=root[1],
                       manifest=manifest, total_items=len(manifest["items"]), **kw)


async def _state(fid):
    async with AsyncSessionLocal() as s:
        return (await s.execute(select(Fork.state, Fork.error).where(Fork.id == fid))).one()


async def _copies(user_id):
    async with AsyncSessionLocal() as s:
        return await _count(s, Observation, Observation.user_id == user_id)


import json

from app.services import fork_runner, fork_worker
from app.services.fork_runner import requeue_stuck


@pytest.mark.asyncio
async def test_requeue_picks_up_only_stuck_forks(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fw-author"), await _mk_user(db, "fw-me")
        root = ("observation", (await _pub(db, author)).id)
        now = _fill(Fork.__table__.c.heartbeat_at)
        old = timedelta(hours=1)
        lost = await _new_fork(db, me, root)
        crashed = await _new_fork(db, me, root, heartbeat_at=now - old)
        await _new_fork(db, me, root, heartbeat_at=now)
        await _new_fork(db, me, root)
        done = await _new_fork(db, me, root, state="ready", heartbeat_at=now - old)
        await db.execute(update(Fork).where(Fork.id.in_([lost.id, crashed.id, done.id])).values(created_at=now - 2 * old))
        await db.commit()
        want = sorted([lost.id, crashed.id])
        queued = []

        async def fake(fork_id):
            queued.append(fork_id)

        monkeypatch.setattr(fork_runner, "enqueue_fork", fake)
        assert await requeue_stuck(db) == want
    assert queued == want


@pytest.mark.asyncio
async def test_worker_drops_malformed_messages_and_runs_good_ones(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    for bad in ("not json", "{}", '{"fork_id": "abc"}', "null", "[]"):
        assert await fork_worker.handle_one(bad) == "invalid"
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fw-author"), await _mk_user(db, "fw-me")
        fid = (await _new_fork(db, me, ("observation", (await _pub(db, author)).id))).id
        me_id = me.id
        await db.commit()
    assert await fork_worker.handle_one(json.dumps({"fork_id": fid})) == "ready"
    assert await _copies(me_id) == 1


import asyncio


@pytest.mark.asyncio
async def test_a_long_copy_keeps_its_claim_fresh_and_nobody_takes_it_over(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    monkeypatch.setattr(fork_runner, "FORK_HEARTBEAT_SECONDS", 0.1)
    monkeypatch.setattr(fork_runner, "FORK_STALE_SECONDS", 1)
    queued = []

    async def fake(fork_id):
        queued.append(fork_id)

    monkeypatch.setattr(fork_runner, "enqueue_fork", fake)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fh-author"), await _mk_user(db, "fh-me")
        fid = (await _new_fork(db, me, ("observation", (await _pub(db, author)).id))).id
        me_id = me.id
        await db.commit()
    real = fork_runner.copy_records
    calls, seen = [], {}

    async def slow(db, fork, user, sources):
        calls.append(1)
        if len(calls) == 1:
            await asyncio.sleep(2.5)  # far longer than the stale limit of one second
            async with AsyncSessionLocal() as other:
                beat, now = (await other.execute(select(Fork.heartbeat_at, func.now()).where(Fork.id == fid))).one()
                seen["age"] = (now - beat).total_seconds()
                seen["stuck"] = await requeue_stuck(other)
                seen["second"] = await fork_runner.run_fork(other, fid)  # a second executor tries to take the fork over
        return await real(db, fork, user, sources)

    monkeypatch.setattr(fork_runner, "copy_records", slow)
    async with AsyncSessionLocal() as db:
        assert await fork_runner.run_fork(db, fid) == "ready"
    assert seen["age"] < 1  # the beat is fresher than the stale limit although the copy has lasted 2.5 s
    assert fid not in seen["stuck"] and fid not in queued
    assert seen["second"] == "skipped"
    assert await _copies(me_id) == 1  # one copy, no duplicate from a takeover


@pytest.mark.asyncio
async def test_the_pulse_stops_when_the_fork_is_no_longer_being_copied(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    monkeypatch.setattr(fork_runner, "FORK_HEARTBEAT_SECONDS", 0.05)
    old = _fill(Fork.__table__.c.heartbeat_at) - timedelta(hours=1)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fp-author"), await _mk_user(db, "fp-me")
        fid = (await _new_fork(db, me, ("observation", (await _pub(db, author)).id), state="ready", heartbeat_at=old)).id
        await db.commit()
    await asyncio.wait_for(fork_runner._pulse(fid), 2)  # returns on its own instead of beating forever
    async with AsyncSessionLocal() as db:
        beat = (await db.execute(select(Fork.heartbeat_at).where(Fork.id == fid))).scalar_one()
    assert abs((beat - old).total_seconds()) < 1  # and a finished fork gets no new pulse
