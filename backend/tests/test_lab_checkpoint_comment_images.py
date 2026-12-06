"""Картинки из текстов попадают в снимок лабы с байтами: подмену и пропажу файла видно."""
import hashlib
from types import SimpleNamespace

import pytest

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Observation
from app.models.social import EntityComment, HypothesisPost, PostComment
from app.services import comment_images
from app.services import lab_checkpoints as svc
from app.services.checkpoint_diff import diff_items
from tests.test_lab_checkpoints import _dirs, _items, _lab_kw, _mk, _snapshot, _url, _world  # noqa: F401
from tests.test_undo import _login

URL = comment_images.URL_PREFIX


@pytest.fixture
def cdir(tmp_path, monkeypatch):
    d = tmp_path / "comments"
    d.mkdir()
    monkeypatch.setattr(comment_images, "DIR", str(d))
    return d


async def _seed(cdir):
    for name in ("1_aaaa.png", "1_bbbb.png", "1_cccc.png"):
        (cdir / name).write_bytes(name.encode())
    w = await _world("owner", "member")
    async with AsyncSessionLocal() as db:
        owner, member = w.uid["owner"], w.uid["member"]
        obs = await _mk(db, Observation, owner, title="o", text=f"see {URL}1_aaaa.png", **_lab_kw(w.lab_id))
        await _mk(db, EntityComment, member, entity_type="observation", entity_id=obs.id,
                  content=f"look\n{URL}1_bbbb.png\n{URL}1_bbbb.png")
        hyp = await _mk(db, Hypothesis, owner, name="h", **_lab_kw(w.lab_id))
        post = await _mk(db, HypothesisPost, owner, hypothesis_id=hyp.id, content="p")
        await _mk(db, PostComment, member, post_id=post.id, content=f"{URL}1_cccc.png")
        await db.commit()
    return w


@pytest.mark.asyncio
async def test_text_images_are_stored_with_bytes_and_survive_the_original(client, cdir):
    w = await _seed(cdir)
    await _login(client, "owner")
    cp = await _snapshot(client, w.lab_id)
    shots = {i.snapshot_data["filename"]: i for i in await _items(cp["id"]) if i.kind == "comment_image"}
    assert sorted(shots) == ["1_aaaa.png", "1_bbbb.png", "1_cccc.png"]
    for name, item in shots.items():
        assert item.blob_sha256 == hashlib.sha256(name.encode()).hexdigest()
    (cdir / "1_bbbb.png").unlink()
    item = shots["1_bbbb.png"]
    r = await client.get(_url(w.lab_id, f"/{cp['id']}/files/{item.id}"))
    assert r.status_code == 200 and r.content == b"1_bbbb.png"
    assert 'filename="1_bbbb.png"' in r.headers["content-disposition"]
    async with AsyncSessionLocal() as db:
        assert await svc.verify_checkpoint(db, cp["id"], check_blobs=True) == []
    svc_path = svc.blob_path(item.blob_sha256)
    with open(svc_path, "wb") as f:
        f.write(b"TAMPERED")
    bad = await client.get(_url(w.lab_id, f"/{cp['id']}/files/{item.id}"))
    assert bad.status_code == 409


@pytest.mark.asyncio
async def test_missing_file_is_marked_and_foreign_paths_are_ignored(client, cdir):
    w = await _world("owner")
    async with AsyncSessionLocal() as db:
        obs = await _mk(db, Observation, w.uid["owner"], title="o", text="o", **_lab_kw(w.lab_id))
        await _mk(db, EntityComment, w.uid["owner"], entity_type="observation", entity_id=obs.id, stance="confirm",
                  content=f"{URL}9_ffff.png\n{URL}../secret.png\n{URL}evil.png")
        await db.commit()
    await _login(client, "owner")
    cp = await _snapshot(client, w.lab_id)
    shots = [i for i in await _items(cp["id"]) if i.kind == "comment_image"]
    assert [(i.snapshot_data["filename"], i.blob_sha256) for i in shots] == [("9_ffff.png", None)]


@pytest.mark.asyncio
async def test_text_images_count_towards_the_snapshot_size_limit(client, cdir, monkeypatch):
    w = await _seed(cdir)
    monkeypatch.setattr(svc, "MAX_CHECKPOINT_BLOB_BYTES", 3)
    await _login(client, "owner")
    r = await client.post(_url(w.lab_id), json={"title": None})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "checkpoint_too_large"


def test_diff_hides_images_of_a_removed_record():
    def item(kind, key):
        return SimpleNamespace(kind=kind, object_key=key, entity_type="observation", entity_id=1,
                               snapshot_data={"title": "t"}, blob_sha256=None)

    before = [item("entity", "entity:observation:1"), item("comment_image", "comment_image:comment:1:1_a.png")]
    assert [r["kind"] for r in diff_items(before, [])] == ["entity"]
