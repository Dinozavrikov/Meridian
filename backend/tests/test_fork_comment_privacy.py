"""Архивные копии чужих комментариев видит только владелец ветки."""
import pytest

from app.models.fork import ForkItem
from tests.test_fork_api import _rows
from tests.test_fork_delete import _branch_with_comment, _count, _forked, _reply, _snapshot_of_copy, _tree
from tests.test_lab_signal import _login


@pytest.mark.asyncio
async def test_foreign_archived_comment_stays_with_the_branch_owner(client, monkeypatch):
    _, oid, cc, me_id, _, _ = await _branch_with_comment(client, monkeypatch)
    await _login(client, "fa-me")
    (mine,) = await _tree(client, oid)
    assert mine["is_archived"] is True and mine["content"] == "original"
    assert (await _reply(client, oid, cc, "my note")).status_code == 200
    assert await _count(client, oid) == 2   # владелец видит копию и свой ответ
    repost = await client.post("/api/v1/feed/repost-comment", json={"comment_id": cc, "target_type": "observation"})
    assert repost.status_code == 404, repost.text
    await _login(client, "fa-author")
    assert await _tree(client, oid) == []
    assert (await _reply(client, oid, cc)).status_code == 400
    fid = await _forked(client, monkeypatch, oid, who="fa-author")
    assert await _rows(ForkItem, ForkItem.fork_id == fid, ForkItem.entity_type == "comment") == []
    items = await _snapshot_of_copy(me_id, oid)
    assert not [i for i in items if i.kind == "comment"]


@pytest.mark.asyncio
async def test_own_archived_comment_is_visible_to_everyone(client, monkeypatch):
    _, oid, _, _, _, _ = await _branch_with_comment(client, monkeypatch, mine=True)
    await _login(client, "fa-author")
    assert [c["content"] for c in await _tree(client, oid)] == ["original"]
