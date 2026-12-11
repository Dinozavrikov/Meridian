"""DELETE /auth/me: при удалении аккаунта чистятся собственные лаборатории
(по образцу delete_lab), файлы вложений/картинок и комментарии пользователя,
а записи с visibility="lab" в удаленных лабах переводятся в "private" с
lab_id=NULL вместо нелегальной комбинации visibility="lab" + lab_id=NULL."""
import os
import hashlib
from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.checkpoints import LabCheckpoint, LabCheckpointItem
from app.models.entities import Observation, EntityImage, EntityAttachment
from app.models.social import EntityComment, Lab
from app.models.user import User
from app.services import attachment_storage as storage
from app.services import image_processing
import app.services.lab_checkpoints as svc
from tests.conftest import create_test_user, add_lab_member
from tests.test_lab_signal import _login


@pytest.fixture(autouse=True)
def _tmp_dirs(tmp_path, monkeypatch):
    """Хранилище вложений и картинок — во временном каталоге (герметичность к ФС)."""
    monkeypatch.setattr(storage, "ATTACHMENTS_DIR", str(tmp_path / "att"))
    monkeypatch.setattr(image_processing, "IMAGES_DIR", str(tmp_path / "img"))
    return tmp_path


async def _create_lab(client, name: str) -> int:
    r = await client.post("/api/v1/labs", json={
        "name": name, "is_public": False, "open_join": False,
        "goal_type": "task", "new_goal_title": f"Goal for {name}",
    })
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _create_obs(client, lab_id=None, visibility="private", title="Test obs"):
    r = await client.post("/api/v1/observations/", json={
        "title": title, "date": "2026-09-20", "author": "tester", "text": "obs body",
        "lab_id": lab_id, "visibility": visibility,
    })
    assert r.status_code in (200, 201), r.text
    return r.json()


def _add_file_row(db, user_id, entity_type, entity_id, storage_path, filename, kind="code"):
    """Реальный файл на диске + строка EntityAttachment (минуя API загрузки)."""
    disk = os.path.join(storage.ATTACHMENTS_DIR, storage_path)
    os.makedirs(os.path.dirname(disk), exist_ok=True)
    with open(disk, "wb") as f:
        f.write(b"print(1)\n")
    db.add(EntityAttachment(
        user_id=user_id, entity_type=entity_type, entity_id=entity_id,
        kind=kind, filename=filename, storage_path=storage_path,
        mime_type="text/x-python", size_bytes=11,
    ))


def _add_image_row(db, user_id, entity_type, entity_id, full, thumb):
    img_dir = image_processing.IMAGES_DIR
    os.makedirs(img_dir, exist_ok=True)
    with open(os.path.join(img_dir, full), "wb") as f:
        f.write(b"fake webp")
    with open(os.path.join(img_dir, thumb), "wb") as f:
        f.write(b"fake thumb")
    db.add(EntityImage(
        user_id=user_id, entity_type=entity_type, entity_id=entity_id,
        filename=full, thumb_filename=thumb, width=1, height=1, size_bytes=5,
    ))


@pytest.mark.asyncio
async def test_delete_account_cleans_labs_files_comments(client, _tmp_dirs):
    # A — владелец лабы, аккаунт которого удаляем. Единственный участник лабы.
    a = await create_test_user("del_a", "pass12345")
    await _login(client, a.username)

    # B — не участник лабы (add_lab_member НЕ вызывается). Свой контент должен остаться.
    b = await create_test_user("del_b", "pass12345")

    lab_id = await _create_lab(client, "A Lab")
    # B не добавляется в лабу — не участник.

    # B создает Наблюдение в лабе с visibility="lab" — строим прямо в БД,
    # мимо API, иначе API не пропустит чужую запись в чужой лабе.
    await _login(client, b.username)
    async with AsyncSessionLocal() as db:
        obs_b_in_lab = Observation(
            user_id=b.id, date="2026-09-20", author=b.username,
            title="B in lab", slug="b-in-lab", text="obs body",
            status="сырое", visibility="lab", lab_id=lab_id,
        )
        db.add(obs_b_in_lab)
        await db.flush()
        obs_b_in_lab_id = obs_b_in_lab.id

        obs_b_out = Observation(
            user_id=b.id, date="2026-09-20", author=b.username,
            title="B out of lab", slug="b-out-of-lab", text="obs body",
            status="сырое", visibility="private", lab_id=None,
        )
        db.add(obs_b_out)
        await db.flush()
        obs_b_out_id = obs_b_out.id
        await db.commit()

    # Возвращаемся под A: Наблюдение в лабе + вложение + картинка + комментарий.
    await _login(client, a.username)
    obs_a = await _create_obs(client, lab_id=lab_id, visibility="lab", title="A in lab")

    async with AsyncSessionLocal() as db:
        _add_file_row(db, a.id, "observation", obs_a["id"], "att_a.py", "a.py")
        _add_image_row(db, a.id, "observation", obs_a["id"], "a_full.webp", "a_thumb.webp")
        db.add(EntityComment(
            entity_type="observation", entity_id=obs_a["id"], author_id=a.id, content="коммент A",
        ))
        await db.commit()

    att_disk = os.path.join(storage.ATTACHMENTS_DIR, "att_a.py")
    img_dir = image_processing.IMAGES_DIR
    assert os.path.exists(att_disk)
    assert os.path.exists(os.path.join(img_dir, "a_full.webp"))
    assert os.path.exists(os.path.join(img_dir, "a_thumb.webp"))

    # Удаление аккаунта A.
    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}

    # Сессия мертва — GET /auth/me -> 401.
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Лаба A удалена.
    async with AsyncSessionLocal() as db:
        assert await db.get(Lab, lab_id) is None

    # Наблюдение B в лабе осталось, но visibility="private", lab_id IS NULL.
    async with AsyncSessionLocal() as db:
        obs = await db.get(Observation, obs_b_in_lab_id)
        assert obs is not None, "Наблюдение B в удаленной лабе не должно быть стерто"
        assert obs.visibility == "private"
        assert obs.lab_id is None

        # Наблюдение B вне лабы — без изменений.
        obs2 = await db.get(Observation, obs_b_out_id)
        assert obs2 is not None and obs2.visibility == "private" and obs2.lab_id is None

    # Файлы A физически удалены с диска.
    assert not os.path.exists(att_disk), "файл вложения A должен быть стерт с диска"
    assert not os.path.exists(os.path.join(img_dir, "a_full.webp"))
    assert not os.path.exists(os.path.join(img_dir, "a_thumb.webp"))

    # Комментарии A удалены.
    async with AsyncSessionLocal() as db:
        comments = (await db.execute(
            select(EntityComment).where(EntityComment.author_id == a.id)
        )).scalars().all()
        assert comments == []


@pytest.mark.asyncio
async def test_delete_account_google_only_is_400(client):
    """Аккаунт без пароля (Google-only) — 400, аккаунт не удаляется."""
    from app.models.user import User
    a = await create_test_user("del_g_tmp", "pass12345")
    await _login(client, a.username)
    async with AsyncSessionLocal() as db:
        u = await db.get(User, a.id)
        u.password_hash = None  # эмулируем Google-only аккаунт
        await db.commit()
    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})
    assert r.status_code == 400, r.text
    assert (await client.get("/api/v1/auth/me")).status_code == 200  # аккаунт на месте
    async with AsyncSessionLocal() as db:
        assert (await db.get(User, a.id)) is not None


@pytest.mark.asyncio
async def test_delete_account_member_present_is_409(client, _tmp_dirs, monkeypatch):
    # A — владелец лабы с участником B; на диске есть блоб снимка этой лабы.
    a = await create_test_user("del409_a", "pass12345")
    await _login(client, a.username)
    b = await create_test_user("del409_b", "pass12345")

    lab_id = await _create_lab(client, "409 Lab")
    await add_lab_member(lab_id, b.id)

    monkeypatch.setattr(svc, "CHECKPOINT_BLOB_DIR", str(_tmp_dirs / "blobs"))
    sha = hashlib.sha256(b"snapshot payload").hexdigest()
    blob_path = svc._blob_path(sha)
    os.makedirs(os.path.dirname(blob_path), exist_ok=True)
    with open(blob_path, "wb") as f:
        f.write(b"snapshot payload")

    async with AsyncSessionLocal() as db:
        cp = LabCheckpoint(
            lab_id=lab_id, created_by=a.id, schema_version=1, tree_hash="t",
            commit_hash="c", item_count=1, blob_bytes=0,
            created_at=datetime.now(timezone.utc),
        )
        db.add(cp)
        await db.flush()
        db.add(LabCheckpointItem(
            checkpoint_id=cp.id, kind="entity", entity_type="observation", entity_id=1,
            object_key="ok", snapshot_data={}, item_hash="ih", blob_sha256=sha, blob_size=16,
        ))
        await db.commit()

    assert os.path.exists(blob_path)

    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})
    assert r.status_code == 409, r.text

    # Аккаунт и лаба на месте, блоб физически цел (ни строк, ни файлов не тронуто).
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    async with AsyncSessionLocal() as db:
        assert await db.get(Lab, lab_id) is not None
        assert (await db.get(User, a.id)) is not None
    assert os.path.exists(blob_path)


@pytest.mark.asyncio
async def test_delete_account_rollback_keeps_files(client, _tmp_dirs, monkeypatch):
    # commit падает после удаления строк — файлы и строки не должны затронуться.
    a = await create_test_user("delrb_a", "pass12345")
    await _login(client, a.username)

    lab_id = await _create_lab(client, "Rollback Lab")

    async with AsyncSessionLocal() as db:
        _add_file_row(db, a.id, "observation", 1, "rb.py", "rb.py")
        _add_image_row(db, a.id, "observation", 1, "rb_full.webp", "rb_thumb.webp")
        await db.commit()
    att_disk = os.path.join(storage.ATTACHMENTS_DIR, "rb.py")
    img_dir = image_processing.IMAGES_DIR
    assert os.path.exists(att_disk)
    assert os.path.exists(os.path.join(img_dir, "rb_full.webp"))
    assert os.path.exists(os.path.join(img_dir, "rb_thumb.webp"))

    real_commit = AsyncSession.commit

    async def failing_commit(self):
        raise RuntimeError("commit boom")

    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    with pytest.raises(RuntimeError, match="commit boom"):
        await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})

    # Пользователь и лаба в БД остались, файлы на диске целы (основной os.remove — после коммита).
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    async with AsyncSessionLocal() as db:
        assert (await db.get(User, a.id)) is not None
        assert await db.get(Lab, lab_id) is not None
    assert os.path.exists(att_disk)
    assert os.path.exists(os.path.join(img_dir, "rb_full.webp"))
    assert os.path.exists(os.path.join(img_dir, "rb_thumb.webp"))
    monkeypatch.setattr(AsyncSession, "commit", real_commit)


@pytest.mark.asyncio
async def test_delete_account_removes_avatar(client, _tmp_dirs, monkeypatch):
    """При удалении аккаунта файл аватара (uploads/avatars) стирается с диска
    после коммита; аватар другого пользователя не пострадает."""
    # Аватары — в отдельном временном каталоге (герметичность к ФС).
    avatar_dir = _tmp_dirs / "avatars"
    monkeypatch.setattr("app.api.v1.users.AVATAR_DIR", str(avatar_dir))

    def _tiny_png() -> bytes:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (30, 120, 200)).save(buf, "PNG")
        return buf.getvalue()

    # A — аккаунт, который удаляем, с реальным аватаром на диске.
    a = await create_test_user("delav_a", "pass12345")
    await _login(client, a.username)
    r = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("a.png", _tiny_png(), "image/png")},
    )
    assert r.status_code == 200, r.text
    avatar_url_a = r.json()["avatar_url"]
    filename_a = avatar_url_a.rsplit("/", 1)[-1]
    disk_path_a = os.path.join(avatar_dir, filename_a)
    assert os.path.exists(disk_path_a), "аватар A должен быть на диске до удаления"

    # B — другой пользователь со своим аватаром; должен остаться цел.
    b = await create_test_user("delav_b", "pass12345")
    await _login(client, b.username)
    r = await client.post(
        "/api/v1/users/me/avatar",
        files={"file": ("b.png", _tiny_png(), "image/png")},
    )
    assert r.status_code == 200, r.text
    avatar_url_b = r.json()["avatar_url"]
    filename_b = avatar_url_b.rsplit("/", 1)[-1]
    disk_path_b = os.path.join(avatar_dir, filename_b)
    assert os.path.exists(disk_path_b), "аватар B должен быть на диске"

    # Удаление аккаунта A.
    await _login(client, a.username)
    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}

    # Сессия мертва.
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    # Аватар A стёрт с диска, аватар B цел.
    assert not os.path.exists(disk_path_a), "файл аватара A должен быть стерт с диска"
    assert os.path.exists(disk_path_b), "файл аватара B должен остаться на диске"

    # Аккаунт B цел: аватар в ответе указывает на существующий файл.
    await _login(client, b.username)
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 200, r.text
    assert r.json()["avatar_url"] == avatar_url_b
    assert os.path.exists(disk_path_b)
