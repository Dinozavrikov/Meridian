"""Фильтр "Мои сборки": каждое назначение зрителя в выбранной ленте попадает ровно в одну группу."""
import pytest
from sqlalchemy import delete

from app.db.session import AsyncSessionLocal
from app.models.entities import Link
from app.models.social import LabMember
from tests.conftest import create_test_user, add_lab_member
from tests.test_personal_cores_api import _assign, _create_entity, _login, _set_visibility

pytestmark = pytest.mark.asyncio
PUBLIC = "/api/v1/feed/groups/public"


def _lab_url(lab_id):
    return f"/api/v1/feed/groups/lab/{lab_id}"


async def _link(user_id, a, b):
    async with AsyncSessionLocal() as db:
        db.add(Link(user_id=user_id, from_type="observation", from_id=a, to_type="observation", to_id=b, link_type="связано"))
        await db.commit()


async def _obs(client, visibility="public", **extra):
    return (await _create_entity(client, "observation", visibility=visibility, **extra))["id"]


async def _pair(client, user_id, **extra):
    core, member = await _obs(client, **extra), await _obs(client, **extra)
    await _link(user_id, core, member)
    return core


async def _put(client, eid):
    r = await _assign(client, "observation", eid)
    assert r.status_code == 200, r.text


async def _get(client, url, **params):
    r = await client.get(url, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _bucket(client, base, bucket, **params):
    return await _get(client, f"{base}/assignments", bucket=bucket, **params)


def _ids(page):
    return [i["entity_id"] for i in page["items"]]


def _counts(page):
    return page["mine_count"], page["waiting_count"], page["outside_count"]


async def _lab(client, name, public):
    r = await client.post("/api/v1/labs", json={"name": name, "is_public": public, "goal_type": "task", "new_goal_title": f"Goal {name}"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def test_harness_assigned_pair_is_marked_mine(client):
    u = await create_test_user("asm_harness")
    await _login(client, u.username)
    core = await _pair(client, u.id)
    await _put(client, core)
    page = await _get(client, PUBLIC, page_size=50)
    assert any(g["mine"] and g["core"]["entity_id"] == core for g in page["groups"])


async def test_every_assignment_is_in_exactly_one_group(client):
    other = await create_test_user("asm_part_other")
    u = await create_test_user("asm_part")
    await _login(client, other.username)
    foreign = await _obs(client)
    await _login(client, u.username)
    assembled = await _pair(client, u.id)
    waiting = await _obs(client)
    private = await _obs(client, "private")
    trashed = await _obs(client)
    for eid in (assembled, waiting, private, trashed, foreign):
        await _put(client, eid)
    r = await client.delete(f"/api/v1/observations/{trashed}")
    assert r.status_code == 204, r.text
    await _login(client, other.username)
    await _set_visibility(client, "observation", foreign, "private")
    await _login(client, u.username)

    assert _counts(await _get(client, PUBLIC)) == (1, 1, 3)
    mine = await _get(client, PUBLIC, mine="true", page_size=50)
    in_mine = [g["core"]["entity_id"] for g in mine["groups"]]
    waiting_page = await _bucket(client, PUBLIC, "waiting")
    outside_page = await _bucket(client, PUBLIC, "outside")
    assert in_mine == [assembled]
    assert _ids(waiting_page) == [waiting]
    assert sorted(_ids(outside_page)) == sorted([private, trashed, foreign])
    everything = in_mine + _ids(waiting_page) + _ids(outside_page)
    assert sorted(everything) == sorted([assembled, waiting, private, trashed, foreign])

    items = {i["entity_id"]: i for i in outside_page["items"]}
    for item in items.values():
        assert set(item) == {"entity_type", "entity_id", "assigned_at", "accessible", "title", "preview"}
    assert items[private]["accessible"] is True and (items[private]["title"] or items[private]["preview"])
    for hidden in (trashed, foreign):
        assert (items[hidden]["accessible"], items[hidden]["title"], items[hidden]["preview"]) == (False, None, None)
    assert waiting_page["items"][0]["accessible"] is True


async def test_other_viewers_and_guests_see_nothing_of_mine(client):
    u = await create_test_user("asm_iso")
    other = await create_test_user("asm_iso_other")
    await _login(client, u.username)
    await _put(client, await _pair(client, u.id))
    await _put(client, await _obs(client))
    await _put(client, await _obs(client, "private"))
    await _login(client, other.username)
    assert _counts(await _get(client, PUBLIC)) == (0, 0, 0)
    assert (await _get(client, PUBLIC, mine="true"))["groups"] == []
    for bucket in ("waiting", "outside"):
        assert (await _bucket(client, PUBLIC, bucket))["items"] == []
    client.cookies.clear()
    assert _counts(await _get(client, PUBLIC)) == (0, 0, 0)
    assert (await _get(client, PUBLIC, mine="true"))["groups"] == []
    assert (await client.get(f"{PUBLIC}/assignments", params={"bucket": "outside"})).status_code == 401


async def test_mine_filter_paginates_and_counts_ignore_other_filters(client):
    u = await create_test_user("asm_pages")
    await _login(client, u.username)
    cores = []
    for _ in range(3):
        cores.append(await _pair(client, u.id))
        await _put(client, cores[-1])
        await _pair(client, u.id)   # чужая для фильтра карточка между сборками
    first = await _get(client, PUBLIC, mine="true", page_size=2, page=1)
    second = await _get(client, PUBLIC, mine="true", page_size=2, page=2)
    assert (first["total"], first["total_pages"]) == (3, 2)
    groups = first["groups"] + second["groups"]
    assert sorted(g["core"]["entity_id"] for g in groups) == sorted(cores)
    assert all(g["mine"] for g in groups)
    typed = await _get(client, PUBLIC, mine="true", types="hypothesis")
    assert typed["total"] == 0 and typed["mine_count"] == 3
    assert (await _get(client, PUBLIC, page_size=1))["mine_count"] == 3


async def test_assignment_lists_paginate_newest_first(client):
    u = await create_test_user("asm_list")
    await _login(client, u.username)
    ids = []
    for _ in range(3):
        ids.append(await _obs(client))
        await _put(client, ids[-1])
    first = await _bucket(client, PUBLIC, "waiting", page_size=2)
    second = await _bucket(client, PUBLIC, "waiting", page_size=2, page=2)
    assert (first["total"], first["total_pages"]) == (3, 2)
    assert _ids(first) + _ids(second) == ids[::-1]
    r = await client.get(f"{PUBLIC}/assignments", params={"bucket": "assembled"})
    assert r.status_code == 422, r.text


async def test_groups_depend_on_the_chosen_feed(client):
    owner = await create_test_user("asm_lab_owner")
    stranger = await create_test_user("asm_lab_stranger")
    member = await create_test_user("asm_lab_member")
    await _login(client, owner.username)
    lab = await _lab(client, "Lab asm", False)
    empty = await _lab(client, "Lab asm empty", False)
    await add_lab_member(lab, member.id)
    await add_lab_member(empty, member.id)
    await _login(client, member.username)
    in_lab = await _pair(client, member.id, visibility="lab", lab_id=lab)
    in_public = await _obs(client)
    await _put(client, in_lab)
    await _put(client, in_public)

    assert _counts(await _get(client, _lab_url(lab))) == (1, 0, 1)
    assert _ids(await _bucket(client, _lab_url(lab), "outside")) == [in_public]
    assert _counts(await _get(client, PUBLIC)) == (0, 1, 1)
    public_outside = await _bucket(client, PUBLIC, "outside")
    assert _ids(public_outside) == [in_lab] and public_outside["items"][0]["accessible"] is True
    # пустая лента не прячет назначения
    assert _counts(await _get(client, _lab_url(empty))) == (0, 0, 2)
    assert sorted(_ids(await _bucket(client, _lab_url(empty), "outside"))) == sorted([in_lab, in_public])

    await _login(client, stranger.username)
    r = await client.get(f"{_lab_url(lab)}/assignments", params={"bucket": "outside"})
    assert r.status_code == 403, r.text


async def test_removed_member_keeps_the_assignment_but_not_the_content(client):
    owner = await create_test_user("asm_gone_owner")
    member = await create_test_user("asm_gone_member")
    await _login(client, owner.username)
    lab = await _lab(client, "Lab asm gone", False)
    await add_lab_member(lab, member.id)
    secret = await _obs(client, "lab", lab_id=lab)
    await _login(client, member.username)
    await _put(client, secret)
    # пока зритель в лаборатории, название ему видно: без этого проверка ниже прошла бы впустую
    before = (await _bucket(client, PUBLIC, "outside"))["items"]
    assert [(i["entity_id"], i["accessible"]) for i in before] == [(secret, True)]
    assert before[0]["title"] or before[0]["preview"]

    async with AsyncSessionLocal() as db:
        await db.execute(delete(LabMember).where(LabMember.lab_id == lab, LabMember.user_id == member.id))
        await db.commit()

    after = (await _bucket(client, PUBLIC, "outside"))["items"]
    assert [(i["entity_id"], i["accessible"], i["title"], i["preview"]) for i in after] == [(secret, False, None, None)]
    r = await client.get(f"{_lab_url(lab)}/assignments", params={"bucket": "outside"})
    assert r.status_code == 403, r.text
    client.cookies.clear()
    r = await client.get(f"{_lab_url(lab)}/assignments", params={"bucket": "outside"})
    assert r.status_code == 401, r.text
