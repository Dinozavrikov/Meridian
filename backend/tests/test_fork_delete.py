from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import comments
from app.db.session import AsyncSessionLocal
from app.models.entities import Observation
from app.models.fork import Fork, ForkItem
from app.models.i18n import ContentTranslation
from app.models.social import EntityComment, Lab
from app.models.user import User
from app.services import fork_delete
from app.services.checkpoint_diff import changed_fields, diff_items
from app.services.checkpoint_redaction import public_rows
from app.services.fork_comments import remove_copy
from app.services.lab_checkpoints import collect_items
from app.services.fork_runner import run_fork
from tests.test_fork_api import _body, _recorder, _rows, _setup
from tests.test_fork_runner import _make, _mk_user
from tests.test_lab_signal import _login


async def _post(client, monkeypatch, src_id, who="fa-me"):
    _recorder(monkeypatch)
    await _login(client, who)
    r = await client.post("/api/v1/forks", json=_body(src_id))
    assert r.status_code == 202, r.text
    return r.json()["id"]


async def _forked(client, monkeypatch, src_id, who="fa-me"):
    fid = await _post(client, monkeypatch, src_id, who)
    async with AsyncSessionLocal() as s:
        await run_fork(s, fid)
    return fid


async def _copy_ids(fid, etype="observation"):
    items = await _rows(ForkItem, ForkItem.fork_id == fid, ForkItem.entity_type == etype)
    return [i.entity_id for i in items]


async def _trashed(oid):
    return (await _rows(Observation, Observation.id == oid))[0].deleted_at is not None


async def _fork_state(fid):
    return (await _rows(Fork, Fork.id == fid))[0].state


@pytest.mark.asyncio
async def test_delete_fork_moves_copies_to_trash_and_keeps_the_source(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    (cid,) = await _copy_ids(fid)
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.status_code == 200, r.text
    assert r.json() == {"state": "deleted", "deleted": 1, "skipped": 0}
    assert await _trashed(cid)
    assert not await _trashed(src_id)
    assert await _fork_state(fid) == "deleted"


@pytest.mark.asyncio
async def test_delete_fork_twice_does_nothing_the_second_time(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    await client.delete(f"/api/v1/forks/{fid}")
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.status_code == 200 and r.json() == {"state": "deleted", "deleted": 0, "skipped": 0}


@pytest.mark.asyncio
async def test_copying_fork_cannot_be_deleted(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _post(client, monkeypatch, src_id)
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.status_code == 409
    assert await _fork_state(fid) == "copying"


@pytest.mark.asyncio
async def test_foreign_fork_is_not_found_and_stays_untouched(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    (cid,) = await _copy_ids(fid)
    await _login(client, "fa-author")
    assert (await client.delete(f"/api/v1/forks/{fid}")).status_code == 404
    assert not await _trashed(cid)
    assert await _fork_state(fid) == "ready"


@pytest.mark.asyncio
async def test_copy_already_in_trash_is_skipped_and_counted(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    (cid,) = await _copy_ids(fid)
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    async with AsyncSessionLocal() as s:
        obj = await s.get(Observation, cid)
        obj.deleted_at = stamp
        await s.commit()
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.json() == {"state": "deleted", "deleted": 0, "skipped": 1}
    assert (await _rows(Observation, Observation.id == cid))[0].deleted_at == stamp


@pytest.mark.asyncio
async def test_refused_copy_is_skipped_not_fatal(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    (cid,) = await _copy_ids(fid)

    async def refuse(*a, **k):
        raise HTTPException(400, "goal")

    monkeypatch.setattr(fork_delete, "soft_delete_entity", refuse)
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.status_code == 200 and r.json() == {"state": "deleted", "deleted": 0, "skipped": 1}
    assert not await _trashed(cid)


@pytest.mark.asyncio
async def test_all_copies_go_to_trash_in_one_transaction(client, monkeypatch):
    _, _, src_id = await _setup()
    fid = await _forked(client, monkeypatch, src_id)
    (cid,) = await _copy_ids(fid)
    real, seen = fork_delete.soft_delete_entity, []

    async def spy(db, etype, obj, user, **kw):
        seen.append(kw)
        return await real(db, etype, obj, user, **kw)

    monkeypatch.setattr(fork_delete, "soft_delete_entity", spy)
    await client.delete(f"/api/v1/forks/{fid}")
    assert seen == [{"commit": False}]
    assert await _trashed(cid)


async def _branch_with_comment(client, monkeypatch, publish=True, mine=False):
    _, me_id, src_id = await _setup()
    async with AsyncSessionLocal() as s:
        third = await _mk_user(s, "fd-third")
        await _make(s, EntityComment, entity_type="observation", entity_id=src_id,
                    author_id=me_id if mine else third.id, content="original", stance="neutral")
        await s.commit()
        third_id = third.id
    fid = await _forked(client, monkeypatch, src_id)
    (oid,) = await _copy_ids(fid)
    (cc,) = await _copy_ids(fid, "comment")
    if publish:
        async with AsyncSessionLocal() as s:
            (await s.get(Observation, oid)).visibility = "public"
            await s.commit()
    return fid, oid, cc, me_id, third_id, src_id


async def _comment(cid):
    return await _rows(EntityComment, EntityComment.id == cid)


async def _unread_ids(client, who):
    await _login(client, who)
    r = await client.get("/api/v1/comments/unread/summary")
    assert r.status_code == 200, r.text
    return [(i["entity_id"], i["count"]) for i in r.json() if i["entity_type"] == "observation"]


@pytest.mark.asyncio
async def test_original_author_cannot_touch_copy_in_published_branch(client, monkeypatch):
    _, _, cc, *_ = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fd-third")
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 403
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 403
    assert (await _comment(cc))[0].content == "original"


@pytest.mark.asyncio
async def test_private_branch_copy_is_not_found_for_original_author(client, monkeypatch):
    _, _, cc, *_ = await _branch_with_comment(client, monkeypatch, publish=False)
    await _login(client, "fd-third")
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 404
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 404
    assert (await _comment(cc))[0].content == "original"


@pytest.mark.asyncio
async def test_branch_owner_can_remove_copy_but_not_edit_it(client, monkeypatch):
    _, _, cc, _, _, src_id = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 403
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    (row,) = await _comment(cc)
    assert row.content == "" and row.removed_at is not None
    originals = await _rows(EntityComment, EntityComment.entity_type == "observation", EntityComment.entity_id == src_id)
    assert [c.content for c in originals] == ["original"]


@pytest.mark.asyncio
async def test_own_comment_copy_stays_editable(client, monkeypatch):
    _, _, cc, *_ = await _branch_with_comment(client, monkeypatch, mine=True)
    await _login(client, "fa-me")
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 200
    assert (await _comment(cc))[0].content == "x"


@pytest.mark.asyncio
async def test_copied_comment_is_not_new_for_branch_owner(client, monkeypatch):
    _, oid, cc, *_ = await _branch_with_comment(client, monkeypatch)
    assert oid not in [i for i, _ in await _unread_ids(client, "fa-me")]
    (item,) = (await client.get(f"/api/v1/comments/observation/{oid}")).json()
    assert item["id"] == cc and item["is_archived"] is True and item["is_new"] is False
    await _login(client, "fd-third")
    r = await client.post(f"/api/v1/comments/observation/{oid}", json={"content": "fresh", "stance": "neutral"})
    assert r.status_code == 200, r.text
    assert (oid, 1) in await _unread_ids(client, "fa-me")


@pytest.mark.asyncio
async def test_reply_to_copy_does_not_notify_original_author(client, monkeypatch):
    _, oid, cc, me_id, third_id, _ = await _branch_with_comment(client, monkeypatch)
    sent = []

    async def fake_send(**kw):
        sent.append(kw["to"])

    monkeypatch.setattr(comments, "send_email", fake_send)
    await _login(client, "fa-author")
    assert (await _reply(client, oid, cc)).status_code == 400   # чужие слова видит только владелец ветки
    await _login(client, "fa-me")
    r = await _reply(client, oid, cc)
    assert r.status_code == 200, r.text
    assert sent == []   # автору оригинала комментария письмо не уходит
    assert oid not in [i for i, _ in await _unread_ids(client, "fd-third")]


@pytest.mark.asyncio
async def test_delete_fork_leaves_archived_comment_alone(client, monkeypatch):
    fid, _, cc, *_ = await _branch_with_comment(client, monkeypatch, publish=False)
    await _login(client, "fa-me")
    r = await client.delete(f"/api/v1/forks/{fid}")
    assert r.json() == {"state": "deleted", "deleted": 1, "skipped": 0}
    assert await _comment(cc)


async def _tree(client, oid):
    r = await client.get(f"/api/v1/comments/observation/{oid}")
    assert r.status_code == 200, r.text
    return r.json()


async def _reply(client, oid, parent, text="reply"):
    return await client.post(f"/api/v1/comments/observation/{oid}",
                             json={"content": text, "parent_id": parent, "stance": "neutral"})


async def _count(client, oid):
    r = await client.get(f"/api/v1/feed/groups/entity/observation/{oid}")
    assert r.status_code == 200, r.text
    found = []

    def walk(v):
        if isinstance(v, dict):
            if v.get("entity_id") == oid and "comment_count" in v:
                found.append(v["comment_count"])
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(r.json())
    assert found, r.json()
    return found[0]


@pytest.mark.asyncio
async def test_removed_copy_leaves_a_blank_stub_and_keeps_replies(client, monkeypatch):
    _, oid, cc, *_ = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    assert (await _reply(client, oid, cc)).status_code == 200
    await _login(client, "fa-me")
    assert await _count(client, oid) == 2   # владелец видит копию и свой ответ: столько и в счетчике
    assert len((await _tree(client, oid))[0]["replies"]) == 1
    await _login(client, "fa-author")
    assert await _tree(client, oid) == []
    assert await _count(client, oid) == 0
    await _login(client, "fa-me")
    async with AsyncSessionLocal() as s:
        s.add(ContentTranslation(entity_type="comment", entity_id=cc, field="content",
                                 source_hash="h", target_lang="en", translated_text="original"))
        await s.commit()
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    (stub,) = await _tree(client, oid)
    assert stub["is_removed"] is True and stub["content"] == "" and stub["stance"] is None
    assert (stub["author_id"], stub["author_username"], stub["author_display"]) == (0, "", "")
    assert [c["content"] for c in stub["replies"]] == ["reply"]
    assert await _count(client, oid) == 1
    await _login(client, "fa-author")   # чужих слов больше нет: заглушку и ответ владельца видят все
    (seen,) = await _tree(client, oid)
    assert seen["is_removed"] and seen["content"] == "" and [c["content"] for c in seen["replies"]] == ["reply"]
    assert await _count(client, oid) == 1
    await _login(client, "fa-me")
    assert not await _rows(ContentTranslation, ContentTranslation.entity_type == "comment", ContentTranslation.entity_id == cc)
    assert (await _reply(client, oid, cc, "late")).status_code == 400
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 403
    r = await client.post("/api/v1/feed/repost-comment", json={"comment_id": cc, "target_type": "observation", "target": "personal"})
    assert r.status_code == 404, r.text


@pytest.mark.asyncio
async def test_removed_copy_without_replies_is_not_shown(client, monkeypatch):
    _, oid, cc, *_ = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    assert await _tree(client, oid) == []
    assert await _count(client, oid) == 0


@pytest.mark.asyncio
async def test_stub_stays_a_stub_even_for_its_own_author(client, monkeypatch):
    _, _, cc, *_ = await _branch_with_comment(client, monkeypatch, mine=True)
    async with AsyncSessionLocal() as s:
        await remove_copy(s, await s.get(EntityComment, cc))
        await s.commit()
    await _login(client, "fa-me")
    assert (await client.patch(f"/api/v1/comments/{cc}", json={"content": "x"})).status_code == 403
    assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    assert (await _comment(cc))[0].content == ""


@pytest.mark.asyncio
async def test_ordinary_comment_is_still_deleted_for_real(client, monkeypatch):
    _, oid, *_ = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    r = await client.post(f"/api/v1/comments/observation/{oid}", json={"content": "mine", "stance": "neutral"})
    assert r.status_code == 200, r.text
    assert (await client.delete(f"/api/v1/comments/{r.json()['id']}")).status_code == 200
    assert not await _comment(r.json()["id"])


async def _snapshot_of_copy(me_id, oid):
    async with AsyncSessionLocal() as s:
        lab = Lab(owner_id=me_id, name="fd", slug="fd-lab")
        s.add(lab)
        await s.flush()
        (await s.get(Observation, oid)).lab_id = lab.id
        await s.commit()
        return await collect_items(s, lab.id)


@pytest.mark.asyncio
async def test_lab_snapshot_keeps_origin_and_hides_it_from_outsiders(client, monkeypatch):
    _, oid, cc, me_id, third_id, src_id = await _branch_with_comment(client, monkeypatch)
    items = await _snapshot_of_copy(me_id, oid)
    origin = {i.object_key: i for i in items if i.kind == "fork_item"}
    assert set(origin) == {f"fork_item:observation:{oid}"}  # чужие слова видит только владелец ветки
    assert origin[f"fork_item:observation:{oid}"].data["source_id"] == src_id
    assert not [i for i in items if i.object_key.endswith(f"comment:{cc}")]
    rows = [SimpleNamespace(kind=i.kind, entity_type=i.entity_type, entity_id=i.entity_id,
                            object_key=i.object_key, snapshot_data=i.data, blob_sha256=None) for i in items]
    assert "fork_item" not in {r.kind for r in public_rows(rows)}
    assert [r["kind"] for r in diff_items([], rows) if r["kind"] in ("entity", "fork_item")] == ["entity"]


@pytest.mark.asyncio
async def test_lab_snapshot_skips_origin_of_a_personal_note(client, monkeypatch):
    _, oid, cc, me_id, *_ = await _branch_with_comment(client, monkeypatch, publish=False, mine=True)
    async with AsyncSessionLocal() as s:
        (await s.get(EntityComment, cc)).stance = None
        await s.commit()
    items = await _snapshot_of_copy(me_id, oid)
    assert [i.object_key for i in items if i.kind == "fork_item"] == [f"fork_item:observation:{oid}"]


def test_column_missing_in_old_snapshot_is_not_a_change():
    assert changed_fields({"content": "a"}, {"content": "a", "removed_at": None}) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("removed_first", [False, True])
async def test_account_deletion_turns_archived_copy_into_stub_and_keeps_replies(client, monkeypatch, removed_first):
    _, oid, cc, _, third_id, src_id = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    assert (await _reply(client, oid, cc)).status_code == 200
    if removed_first:
        await _login(client, "fa-me")
        assert (await client.delete(f"/api/v1/comments/{cc}")).status_code == 200
    await _login(client, "fd-third")
    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": "pass12345"})
    assert r.status_code == 200, r.text
    assert not await _rows(User, User.id == third_id)
    (row,) = await _comment(cc)
    assert row.content == "" and row.removed_at is not None
    assert (await _rows(User, User.id == row.author_id))[0].username == "system"
    (item,) = await _rows(ForkItem, ForkItem.entity_type == "comment", ForkItem.entity_id == cc)
    assert item.source_author_id is None
    assert not await _rows(EntityComment, EntityComment.entity_type == "observation", EntityComment.entity_id == src_id)
    await _login(client, "fa-me")
    (stub,) = await _tree(client, oid)
    assert stub["is_removed"] is True and [c["content"] for c in stub["replies"]] == ["reply"]
