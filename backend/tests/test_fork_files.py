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
import pytest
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


import os

from app.models.entities import EntityAttachment, EntityAttachmentVersion, EntityImage
from app.services import attachment_storage as att_storage
from app.services import image_processing as img
from app.services.fork_files import ForkFilesTooLarge, copy_files, discard_files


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


async def _image(db, owner, rec, i_dir, data=b"IMG", description="a cat"):
    base = uuid.uuid4().hex
    (i_dir / f"{base}.webp").write_bytes(data)
    (i_dir / f"{base}_thumb.webp").write_bytes(data + b"t")
    return await _make(db, EntityImage, user_id=owner.id, entity_type="observation", entity_id=rec.id,
                       filename=f"{base}.webp", thumb_filename=f"{base}_thumb.webp",
                       size_bytes=len(data), description=description)


async def _pub(db, author):
    return await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)


@pytest.mark.asyncio
async def test_attachment_is_copied_to_its_own_file(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        att = await _attach(db, author, src, b"hello")
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        res = await copy_files(db, me, idmap)
        cp = await _one(db, EntityAttachment, EntityAttachment.user_id == me.id)
        assert cp.entity_id == idmap[("observation", src.id)] and cp.storage_path != att.storage_path
        assert (a_dir / cp.storage_path).read_bytes() == b"hello"
        (a_dir / cp.storage_path).unlink()
        assert (a_dir / att.storage_path).read_bytes() == b"hello"
        assert (res.copied, res.skipped, res.total_bytes) == (1, 0, 5)
        assert res.written == [str(a_dir / cp.storage_path)]
        assert (cp.filename, cp.mime_type, cp.size_bytes) == (att.filename, att.mime_type, 5)


@pytest.mark.asyncio
async def test_image_is_copied_with_both_files_and_description(monkeypatch, tmp_path):
    _, i_dir = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        orig = await _image(db, author, src, i_dir)
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        res = await copy_files(db, me, idmap)
        cp = await _one(db, EntityImage, EntityImage.user_id == me.id)
        base = cp.filename.split(".")[0]
        assert cp.filename != orig.filename and cp.thumb_filename == f"{base}_thumb.webp"
        assert (i_dir / cp.filename).read_bytes() == b"IMG"
        assert (i_dir / cp.thumb_filename).read_bytes() == b"IMGt"
        assert (cp.description, cp.size_bytes) == ("a cat", 3)
        assert (i_dir / orig.filename).exists() and (i_dir / orig.thumb_filename).exists()
        assert len(res.written) == 2 and res.copied == 1


@pytest.mark.asyncio
async def test_deleted_attachment_is_not_copied(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"live")
        await _attach(db, author, src, b"gone", deleted_at=_fill(EntityAttachment.__table__.c.deleted_at))
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        await copy_files(db, me, idmap)
        assert (await _one(db, EntityAttachment, EntityAttachment.user_id == me.id)).size_bytes == 4


@pytest.mark.asyncio
async def test_missing_source_file_is_skipped_not_fatal(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"one")
        lost = await _attach(db, author, src, b"two")
        (a_dir / lost.storage_path).unlink()
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        res = await copy_files(db, me, idmap)
        assert (res.copied, res.skipped) == (1, 1)
        assert await _count(db, EntityAttachment, EntityAttachment.user_id == me.id) == 1


@pytest.mark.asyncio
async def test_byte_limit_is_checked_before_anything_is_written(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"12345")
        await _attach(db, author, src, b"67890")
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        before = sorted(os.listdir(a_dir))
        with pytest.raises(ForkFilesTooLarge) as err:
            await copy_files(db, me, idmap, max_bytes=9)
        assert (err.value.total, err.value.limit) == (10, 9)
        assert sorted(os.listdir(a_dir)) == before
        assert (await copy_files(db, me, idmap, max_bytes=10)).copied == 2


@pytest.mark.asyncio
async def test_failure_midway_removes_the_files_already_written(monkeypatch, tmp_path):
    a_dir, _ = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        await _attach(db, author, src, b"one")
        await _attach(db, author, src, b"two")
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        before = sorted(os.listdir(a_dir))
        real, calls = att_storage.save_attachment_file, {"n": 0}

        def flaky(raw, ext):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk full")
            return real(raw, ext)

        monkeypatch.setattr(att_storage, "save_attachment_file", flaky)
        with pytest.raises(OSError):
            await copy_files(db, me, idmap)
        assert calls["n"] == 2 and sorted(os.listdir(a_dir)) == before


@pytest.mark.asyncio
async def test_attachment_versions_are_not_copied(monkeypatch, tmp_path):
    _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "ff-author"), await _mk_user(db, "ff-me")
        src = await _pub(db, author)
        att = await _attach(db, author, src, b"v2")
        await _make(db, EntityAttachmentVersion, attachment_id=att.id)
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        await copy_files(db, me, idmap)
        cp = await _one(db, EntityAttachment, EntityAttachment.user_id == me.id)
        assert await _count(db, EntityAttachmentVersion, EntityAttachmentVersion.attachment_id == cp.id) == 0
        assert await _count(db, EntityAttachmentVersion) == 1


@pytest.mark.asyncio
async def test_discard_files_removes_existing_and_ignores_missing(monkeypatch, tmp_path):
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(b"x")
    discard_files([str(a), str(b)])
    assert not a.exists() and not b.exists()
