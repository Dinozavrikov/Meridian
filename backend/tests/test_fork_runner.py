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


import datetime as dt
from datetime import timedelta

from sqlalchemy import update

from app.db.session import AsyncSessionLocal
from app.services import fork_runner
from app.services.fork_graph import build_manifest
from app.services.fork_runner import run_fork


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


@pytest.mark.asyncio
async def test_run_fork_copies_everything_and_marks_ready(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"hello")
        other = await _mk_user(db, "fr-other")
        await _make(db, EntityComment, entity_type="observation", entity_id=src.id, author_id=author.id, content="note")
        await _make(db, EntityComment, entity_type="observation", entity_id=src.id, author_id=other.id, content="talk")
        fid = (await _new_fork(db, me, ("observation", src.id))).id
        me_id, src_id = me.id, src.id
        assert await run_fork(db, fid) == "ready"
    async with AsyncSessionLocal() as db:
        f = await db.get(Fork, fid)
        assert (f.state, f.done_items, f.total_items, f.total_bytes, f.error) == ("ready", 1, 1, 5, None)
        assert f.finished_at is not None and f.heartbeat_at is not None
        cp = await _one(db, Observation, Observation.user_id == me_id)
        assert cp.visibility == "private" and cp.id != src_id
        att = await _one(db, EntityAttachment, EntityAttachment.user_id == me_id)
        assert (a_dir / att.storage_path).exists()
        assert await _count(db, ForkItem, ForkItem.fork_id == fid) == 2  # the record and the public comment, not the owner's note
        copied = (await db.execute(select(EntityComment.content).where(
            EntityComment.entity_id == cp.id, EntityComment.entity_type == "observation"))).scalars().all()
        assert copied == ["talk"]


@pytest.mark.asyncio
async def test_run_fork_is_idempotent_and_ignores_unknown_forks(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        fid = (await _new_fork(db, me, ("observation", src.id))).id
        me_id = me.id
        assert await run_fork(db, fid) == "ready"
        assert await run_fork(db, fid) == "ready"
        # a duplicate queue message long after the claim must not copy again
        await db.execute(update(Fork).where(Fork.id == fid).values(
            heartbeat_at=_fill(Fork.__table__.c.heartbeat_at) - timedelta(hours=1)))
        await db.commit()
        assert await run_fork(db, fid) == "ready"
        assert await run_fork(db, 999999) == "missing"
    assert await _copies(me_id) == 1


@pytest.mark.asyncio
async def test_cancel_before_start_copies_nothing(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        fid = (await _new_fork(db, me, ("observation", src.id), state="cancelled")).id
        me_id = me.id
        assert await run_fork(db, fid) == "cancelled"
    assert await _copies(me_id) == 0 and (await _state(fid))[0] == "cancelled"


@pytest.mark.asyncio
async def test_cancel_during_copy_rolls_back_rows_and_files(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"hello")
        fid = (await _new_fork(db, me, ("observation", src.id))).id
        me_id = me.id
        before = sorted(os.listdir(a_dir))
        real = fork_runner.copy_files

        async def cancelling(*a, **k):
            res = await real(*a, **k)
            async with AsyncSessionLocal() as other:
                await other.execute(update(Fork).where(Fork.id == fid).values(state="cancelled"))
                await other.commit()
            return res

        monkeypatch.setattr(fork_runner, "copy_files", cancelling)
        assert await run_fork(db, fid) == "cancelled"
    assert await _state(fid) == ("cancelled", None)
    assert await _copies(me_id) == 0
    assert sorted(os.listdir(a_dir)) == before
    async with AsyncSessionLocal() as db:
        assert await _count(db, ForkItem, ForkItem.fork_id == fid) == 0


@pytest.mark.asyncio
async def test_source_made_private_or_deleted_after_manifest_fails_cleanly(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        hidden, gone = await _pub(db, author), await _pub(db, author)
        await _attach(db, author, hidden, b"x")
        f1 = (await _new_fork(db, me, ("observation", hidden.id))).id
        f2 = (await _new_fork(db, me, ("observation", gone.id))).id
        me_id = me.id
        before = sorted(os.listdir(a_dir))
        hidden.visibility = "private"
        gone.deleted_at = _fill(Observation.__table__.c.deleted_at)
        await db.flush()
        assert await run_fork(db, f1) == "failed"
        assert await run_fork(db, f2) == "failed"
    assert await _state(f1) == ("failed", "source_unavailable")
    assert await _state(f2) == ("failed", "source_unavailable")
    assert await _copies(me_id) == 0 and sorted(os.listdir(a_dir)) == before


@pytest.mark.asyncio
async def test_unexpected_error_marks_failed_and_leaves_no_files(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"one")
        await _attach(db, author, src, b"two")
        fid = (await _new_fork(db, me, ("observation", src.id))).id
        me_id = me.id
        before = sorted(os.listdir(a_dir))
        real, calls = att_storage.save_attachment_file, {"n": 0}

        def flaky(raw, ext):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk full")
            return real(raw, ext)

        monkeypatch.setattr(att_storage, "save_attachment_file", flaky)
        assert await run_fork(db, fid) == "failed"
    assert await _state(fid) == ("failed", "internal")
    assert await _copies(me_id) == 0 and sorted(os.listdir(a_dir)) == before


@pytest.mark.asyncio
async def test_fresh_claim_blocks_a_second_executor_but_a_stale_one_is_taken_over(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    now = _fill(Fork.__table__.c.heartbeat_at)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        fid = (await _new_fork(db, me, ("observation", src.id), heartbeat_at=now)).id
        me_id = me.id
        assert await run_fork(db, fid) == "skipped"
        assert (await _state(fid))[0] == "copying"
        await db.execute(update(Fork).where(Fork.id == fid).values(heartbeat_at=now - timedelta(hours=1)))
        await db.commit()
        assert await run_fork(db, fid) == "ready"
    assert await _copies(me_id) == 1


@pytest.mark.asyncio
async def test_fork_over_the_byte_ceiling_fails_with_its_code(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    monkeypatch.setattr(fork_runner, "FORK_MAX_BYTES", 4)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"12345")
        fid = (await _new_fork(db, me, ("observation", src.id))).id
        me_id = me.id
        before = sorted(os.listdir(a_dir))
        assert await run_fork(db, fid) == "failed"
    assert await _state(fid) == ("failed", "files_too_large")
    assert await _copies(me_id) == 0 and sorted(os.listdir(a_dir)) == before


async def _with_comment_image(db, monkeypatch, tmp_path):
    from app.services import fork_files

    a_dir, _ = _dirs(monkeypatch, tmp_path)
    c_dir = tmp_path / "comments"
    c_dir.mkdir()
    monkeypatch.setattr(fork_files, "COMMENT_IMG_DIR", str(c_dir))
    (c_dir / "1_abcd.png").write_bytes(b"12345678")
    author, me = await _mk_user(db, "fr-author"), await _mk_user(db, "fr-me")
    other = await _mk_user(db, "fr-other")
    src = await _pub(db, author)
    await _attach(db, author, src, b"hello")
    old = dt.datetime(2020, 1, 1)
    await _make(db, EntityComment, entity_type="observation", entity_id=src.id, author_id=other.id,
                content="look\n/api/uploads/comments/1_abcd.png", created_at=old, updated_at=old)
    fid = (await _new_fork(db, me, ("observation", src.id))).id
    return fid, me.id, a_dir, c_dir, old


@pytest.mark.asyncio
async def test_run_fork_copies_comment_images_and_keeps_dates(monkeypatch, tmp_path):
    async with AsyncSessionLocal() as db:
        fid, me_id, _, c_dir, old = await _with_comment_image(db, monkeypatch, tmp_path)
        assert await run_fork(db, fid) == "ready"
    async with AsyncSessionLocal() as db:
        f = await db.get(Fork, fid)
        assert (f.done_items, f.total_items, f.total_bytes) == (1, 1, 13)
        cp = await _one(db, Observation, Observation.user_id == me_id)
        c = await _one(db, EntityComment, EntityComment.entity_type == "observation", EntityComment.entity_id == cp.id)
        new = c.content.rsplit("/", 1)[-1]
        assert new != "1_abcd.png" and (c_dir / new).read_bytes() == b"12345678"
        assert c.updated_at == old
    assert len(os.listdir(c_dir)) == 2


@pytest.mark.asyncio
async def test_attachments_and_comment_images_share_one_ceiling(monkeypatch, tmp_path):
    monkeypatch.setattr(fork_runner, "FORK_MAX_BYTES", 10)
    async with AsyncSessionLocal() as db:
        fid, me_id, a_dir, c_dir, _ = await _with_comment_image(db, monkeypatch, tmp_path)
        before = sorted(os.listdir(a_dir))
        assert await run_fork(db, fid) == "failed"
    assert await _state(fid) == ("failed", "files_too_large")
    assert await _copies(me_id) == 0
    assert sorted(os.listdir(a_dir)) == before and os.listdir(c_dir) == ["1_abcd.png"]


@pytest.mark.asyncio
async def test_cancel_after_comment_images_removes_them(monkeypatch, tmp_path):
    async with AsyncSessionLocal() as db:
        fid, me_id, a_dir, c_dir, _ = await _with_comment_image(db, monkeypatch, tmp_path)
        before = sorted(os.listdir(a_dir))
        real = fork_runner.copy_comment_images

        async def cancelling(*a, **k):
            res = await real(*a, **k)
            assert len(res.written) == 1
            async with AsyncSessionLocal() as other:
                await other.execute(update(Fork).where(Fork.id == fid).values(state="cancelled"))
                await other.commit()
            return res

        monkeypatch.setattr(fork_runner, "copy_comment_images", cancelling)
        assert await run_fork(db, fid) == "cancelled"
    assert await _copies(me_id) == 0
    assert sorted(os.listdir(a_dir)) == before and os.listdir(c_dir) == ["1_abcd.png"]


async def _evidence_world(db, owner, hyp_kw=None):
    from app.core.prediction_status import CONFIRMED_PREDICTION_STATUSES
    from app.models.entities import HypStatusHistory

    hyp = await _make(db, Hypothesis, user_id=owner.id, visibility="public", lab_id=None, maturity=3,
                      evidence_signal=5.0, status="подтвердилось", **(hyp_kw or {}))
    await _make(db, HypStatusHistory, hypothesis_id=hyp.id, status="идея", changed_at="2026-01-01")
    obs = await _make(db, Observation, user_id=owner.id, visibility="public", lab_id=None, importance=5, author="a")
    await _support(db, owner.id, obs.id, hyp.id)
    await _source(db, owner.id, hyp.id)
    await _make(db, Prediction, user_id=owner.id, visibility="public", lab_id=None, hypothesis_id=hyp.id,
                status=CONFIRMED_PREDICTION_STATUSES[0], signal_contribution=1.0, confirms_hypothesis_if_true=True)
    return hyp


async def _support(db, user_id, obs_id, hyp_id):
    await _make(db, Link, user_id=user_id, from_type="observation", from_id=obs_id,
                to_type="hypothesis", to_id=hyp_id, link_type="подтверждает")


async def _source(db, user_id, hyp_id):
    await _make(db, SourceDocument, user_id=user_id, entity_type="hypothesis", entity_id=hyp_id,
                status="done", verdict="confirms")


async def _run(db, user, hyp_id):
    fid = (await _new_fork(db, user, ("hypothesis", hyp_id))).id
    assert await run_fork(db, fid) == "ready"
    return fid


async def _copy_of(db, fid, etype, model):
    item = await _one(db, ForkItem, ForkItem.fork_id == fid, ForkItem.entity_type == etype)
    return item, await db.get(model, item.entity_id, populate_existing=True)


@pytest.mark.asyncio
async def test_fork_of_a_foreign_hypothesis_starts_own_verification_from_zero(monkeypatch, tmp_path):
    from app.models.entities import HypStatusHistory
    from app.services.evidence_diversity import compute_evidence_diversity
    from app.services.hypothesis_evidence import observation_evidence, observation_evidence_bulk

    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fo-author"), await _mk_user(db, "fo-me")
        src = await _evidence_world(db, author)
        author_id, me_id = author.id, me.id
        fid = await _run(db, me, src.id)
    async with AsyncSessionLocal() as db:
        item, hyp = await _copy_of(db, fid, "hypothesis", Hypothesis)
        assert (hyp.maturity, hyp.evidence_signal, hyp.status) == (0, 0.0, "идея")
        assert await _count(db, HypStatusHistory, HypStatusHistory.hypothesis_id == hyp.id) == 0
        assert (item.inherited["maturity"], item.inherited["evidence_signal"]) == (3, 5.0)
        assert item.inherited["history"] == [["идея", "2026-01-01"]] and len(item.inherited["sources"]) == 1
        assert item.origin_author_id == author_id
        assert await observation_evidence(db, me_id, hyp.id) == []
        assert await observation_evidence_bulk(db, [hyp]) == {hyp.id: []}
        assert (await compute_evidence_diversity(db, hyp))["confirming"]["count"] == 0
        own = await _make(db, Observation, user_id=me_id, visibility="private", lab_id=None, importance=3, author="b")
        await _support(db, me_id, own.id, hyp.id)
        await _source(db, me_id, hyp.id)
        assert [e[0] for e in await observation_evidence(db, me_id, hyp.id)] == [own.id]
        assert (await compute_evidence_diversity(db, hyp))["confirming"]["count"] == 2


@pytest.mark.asyncio
async def test_fork_of_own_hypothesis_keeps_its_verification(monkeypatch, tmp_path):
    from app.models.entities import HypStatusHistory
    from app.services.hypothesis_evidence import observation_evidence

    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fo-me")
        src = await _evidence_world(db, me)
        me_id = me.id
        fid = await _run(db, me, src.id)
    async with AsyncSessionLocal() as db:
        item, hyp = await _copy_of(db, fid, "hypothesis", Hypothesis)
        assert (hyp.maturity, hyp.evidence_signal, hyp.status) == (3, 5.0, "подтвердилось")
        assert item.inherited is None and item.origin_author_id == me_id
        assert await _count(db, HypStatusHistory, HypStatusHistory.hypothesis_id == hyp.id) == 1
        assert len(await observation_evidence(db, me_id, hyp.id)) == 1


@pytest.mark.asyncio
async def test_first_author_survives_a_chain_and_own_refork(monkeypatch, tmp_path):
    from app.services.hypothesis_evidence import observation_evidence

    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        first = await _mk_user(db, "fo-first")
        middle, me = await _mk_user(db, "fo-middle"), await _mk_user(db, "fo-me")
        await db.commit()
        for u in (first, middle, me):
            await db.refresh(u)
        src = await _evidence_world(db, first)
        first_id, middle_id, me_id = first.id, middle.id, me.id
        f1 = await _run(db, middle, src.id)
        _, h1 = await _copy_of(db, f1, "hypothesis", Hypothesis)
        _, o1 = await _copy_of(db, f1, "observation", Observation)
        h1.visibility, o1.visibility, h1.maturity = "public", "public", 2
        await db.commit()
        await db.refresh(me)
        f2 = await _run(db, me, h1.id)
        i2, h2 = await _copy_of(db, f2, "hypothesis", Hypothesis)
        o_item, _ = await _copy_of(db, f2, "observation", Observation)
        assert (o_item.origin_author_id, o_item.source_author_id) == (first_id, middle_id)
        assert i2.inherited["maturity"] == 2 and h2.maturity == 0
        h2.maturity = 1
        await db.commit()
        await db.refresh(me)
        f3 = await _run(db, me, h2.id)
        _, h3 = await _copy_of(db, f3, "hypothesis", Hypothesis)
        o3, _ = await _copy_of(db, f3, "observation", Observation)
        assert h3.maturity == 1
        assert o3.origin_author_id == first_id
        assert await observation_evidence(db, me_id, h3.id) == []
        assert len((await _copy_of(db, f3, "hypothesis", Hypothesis))[0].inherited["sources"]) == 1


@pytest.mark.asyncio
async def test_lab_votes_do_not_revive_an_inherited_observation(monkeypatch, tmp_path):
    from app.models.social import Lab, LabMember
    from app.services.hypothesis_evidence import foreign_observation_signal

    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fo-author"), await _mk_user(db, "fo-me")
        voter = await _mk_user(db, "fo-voter")
        src = await _evidence_world(db, author)
        me_id, voter_id = me.id, voter.id
        fid = await _run(db, me, src.id)
        _, hyp = await _copy_of(db, fid, "hypothesis", Hypothesis)
        _, obs = await _copy_of(db, fid, "observation", Observation)
        lab = await _make(db, Lab, owner_id=me_id)
        hyp.lab_id = obs.lab_id = lab.id
        await _make(db, LabMember, lab_id=lab.id, user_id=voter_id)
        await _support(db, voter_id, obs.id, hyp.id)
        assert await foreign_observation_signal(db, hyp) == 0.0
