import os
import re
import uuid

import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.entities import Observation
from app.models.fork import Fork
from app.models.social import EntityComment
from app.services.fork_copy import copy_records
from app.services.fork_files import (
    ForkFilesTooLarge,
    copy_comment_images,
    discard_files,
)

IMG_BYTES = b"\x89PNG\r\n\x1a\nfake-png"


async def _mk_user(db, username="fci-u"):
    from app.core.security import hash_password
    from app.models.user import User

    user = User(
        username=username,
        email=f"{username}@example.com",
        password_hash=hash_password("pass12345"),
        display_name=username,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


def _fill(col):
    import datetime as dt

    import sqlalchemy as sa

    t = col.type
    if isinstance(t, sa.DateTime):
        return dt.datetime.now(dt.UTC) if t.timezone else dt.datetime.now()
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
        has_value = col.default is not None and getattr(col.default, "arg", None) != ""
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
    from sqlalchemy import func

    return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


async def _one(db, model, *where):
    rows = (await db.execute(select(model).where(*where))).scalars().all()
    assert len(rows) == 1, (model.__name__, len(rows))
    return rows[0]


async def _pub(db, author):
    return await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)


def _dirs(monkeypatch, tmp_path):
    c = tmp_path / "comments"
    c.mkdir()
    monkeypatch.setattr("app.services.fork_files.COMMENT_IMG_DIR", str(c))
    return c


async def _comment(db, author, obs, content, stance="neutral"):
    return await _make(
        db,
        EntityComment,
        entity_type="observation",
        entity_id=obs.id,
        author_id=author.id,
        content=content,
        stance=stance,
    )


async def _fork_copy(db, me, obs, comment):
    fork = await _fork(db, me)
    idmap = await copy_records(db, fork, me, [("observation", obs.id)])
    assert ("comment", comment.id) in idmap
    return fork, idmap


@pytest.mark.asyncio
async def test_comment_image_copied_to_its_own_file(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    (c_dir / "123_abcd.png").write_bytes(IMG_BYTES)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(
            db,
            author,
            src,
            "lead\n/api/uploads/comments/123_abcd.png\ntail",
        )
        _, idmap = await _fork_copy(db, me, src, comment)
        res = await copy_comment_images(db, me, idmap)
        assert res.copied == 1 and res.skipped == 0 and res.total_bytes == len(IMG_BYTES)
        assert len(res.written) == 1
        new_name = os.path.basename(res.written[0])
        assert re.match(r"^\d+_[a-f0-9]+\.png$", new_name)
        assert new_name.startswith(str(me.id) + "_")
        assert (c_dir / new_name).read_bytes() == IMG_BYTES
        # исходный комментарий не меняется
        orig = await _one(db, EntityComment, EntityComment.id == comment.id)
        assert "/api/uploads/comments/123_abcd.png" in orig.content
        # копия комментария ссылается на новый файл
        cp = await _one(db, EntityComment, EntityComment.id == idmap[("comment", comment.id)])
        assert f"/api/uploads/comments/{new_name}" in cp.content
        assert "/api/uploads/comments/123_abcd.png" not in cp.content
        # копия переживает удаление исходного файла
        (c_dir / "123_abcd.png").unlink()
        assert (c_dir / new_name).exists()
        assert (c_dir / "123_abcd.png").exists() is False


@pytest.mark.asyncio
async def test_duplicate_url_in_one_comment_copied_once(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    (c_dir / "123_abcd.png").write_bytes(IMG_BYTES)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(
            db,
            author,
            src,
            "a\n/api/uploads/comments/123_abcd.png\nb\n/api/uploads/comments/123_abcd.png\nc",
        )
        _, idmap = await _fork_copy(db, me, src, comment)
        res = await copy_comment_images(db, me, idmap)
        assert res.copied == 1 and res.skipped == 0 and res.total_bytes == len(IMG_BYTES)
        assert len(res.written) == 1
        new_name = os.path.basename(res.written[0])
        assert re.match(r"^\d+_[a-f0-9]+\.png$", new_name)
        assert new_name.startswith(str(me.id) + "_")
        assert (c_dir / new_name).read_bytes() == IMG_BYTES
        cp = await _one(db, EntityComment, EntityComment.id == idmap[("comment", comment.id)])
        assert cp.content.count(f"/api/uploads/comments/{new_name}") == 2
        assert "/api/uploads/comments/123_abcd.png" not in cp.content
        # orig untouched
        orig = await _one(db, EntityComment, EntityComment.id == comment.id)
        assert orig.content.count("/api/uploads/comments/123_abcd.png") == 2


@pytest.mark.asyncio
async def test_foreign_paths_are_not_copied(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(
            db,
            author,
            src,
            "a\n/api/uploads/comments/../x.jpg\nb\n/api/uploads/comments/not-a-name\nc\n/etc/passwd",
        )
        _, idmap = await _fork_copy(db, me, src, comment)
        res = await copy_comment_images(db, me, idmap)
        assert res.copied == 0 and res.skipped == 0 and res.total_bytes == 0
        assert res.written == []
        assert list(os.listdir(c_dir)) == []
        cp = await _one(db, EntityComment, EntityComment.id == idmap[("comment", comment.id)])
        assert cp.content == comment.content


@pytest.mark.asyncio
async def test_byte_limit_checked_before_any_write(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    (c_dir / "555_ffff.jpg").write_bytes(IMG_BYTES)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(db, author, src, "t\n/api/uploads/comments/555_ffff.jpg")
        _, idmap = await _fork_copy(db, me, src, comment)
        before = sorted(os.listdir(c_dir))
        with pytest.raises(ForkFilesTooLarge) as err:
            await copy_comment_images(db, me, idmap, max_bytes=len(IMG_BYTES) - 1)
        assert err.value.total == len(IMG_BYTES)
        assert sorted(os.listdir(c_dir)) == before
        assert (await copy_comment_images(db, me, idmap, max_bytes=len(IMG_BYTES))).copied == 1


@pytest.mark.asyncio
async def test_failure_midway_removes_written_files(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    (c_dir / "111_aaaa.png").write_bytes(IMG_BYTES)
    (c_dir / "222_bbbb.png").write_bytes(IMG_BYTES)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(
            db, author, src, "t\n/api/uploads/comments/111_aaaa.png\n/api/uploads/comments/222_bbbb.png"
        )
        _, idmap = await _fork_copy(db, me, src, comment)
        real = copy_comment_images.__globals__["_write_new"]
        calls = {"n": 0}

        def flaky(directory, name, raw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk full")
            return real(directory, name, raw)

        monkeypatch.setattr("app.services.fork_files._write_new", flaky)
        with pytest.raises(OSError):
            await copy_comment_images(db, me, idmap)
        assert calls["n"] == 2
        assert sorted(os.listdir(c_dir)) == ["111_aaaa.png", "222_bbbb.png"]


@pytest.mark.asyncio
async def test_missing_source_file_is_skipped(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    async with AsyncSessionLocal() as db:
        author, me = await _mk_user(db, "fci-author"), await _mk_user(db, "fci-me")
        src = await _pub(db, author)
        comment = await _comment(db, author, src, "t\n/api/uploads/comments/777_ffff.png")
        _, idmap = await _fork_copy(db, me, src, comment)
        res = await copy_comment_images(db, me, idmap)
        assert (res.copied, res.skipped) == (0, 1)
        assert res.total_bytes == 0
        assert res.written == []
        assert list(os.listdir(c_dir)) == []


@pytest.mark.asyncio
async def test_discard_files_ignores_missing_and_removes_existing(monkeypatch, tmp_path):
    c_dir = _dirs(monkeypatch, tmp_path)
    a = c_dir / "a.bin"
    a.write_bytes(b"x")
    discard_files([str(a), str(c_dir / "b.bin")])
    assert not a.exists()


def test_regex_accepts_only_server_names():
    from app.services.fork_files import _SERVER_IMG_NAME as rx

    assert rx.match("7_4a3f.png")
    assert rx.match("7_4a3f.jpg")
    assert rx.match("7_4a3f.jpeg")
    assert rx.match("7_4a3f.webp")
    assert not rx.match("7_4a3f.gif")
    assert not rx.match("../x.png")
    assert not rx.match("/abs/x.png")
    assert not rx.match("7_4a3f.PNG")
    assert not rx.match("7_zz.png")
    assert not rx.match("x.png")
