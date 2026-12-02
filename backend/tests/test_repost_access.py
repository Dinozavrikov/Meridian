"""Матрица доступа для репостов (/feed/repost, /feed/repost-comment).

Каждый тест красный без исправления feed.py и зеленый с ним. Сущности создаются
через реальные HTTP-маршруты; побочные эффекты проверяются напрямую в БД."""
import pytest
from sqlalchemy import select, func

from app.db.session import AsyncSessionLocal
from app.models.entities import Observation, Event
from app.models.social import Repost
from tests.conftest import create_test_user, add_lab_member
from tests.test_soft_delete_api import _delete_url


async def _login(client, username, password="pass12345"):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text


async def _create_lab(client, name, is_public=False):
    r = await client.post("/api/v1/labs", json={
        "name": name, "is_public": is_public,
        "goal_type": "task", "new_goal_title": f"Goal for {name}",
    })
    assert r.status_code == 200, r.text
    return r.json()


async def _create_obs(client, lab_id=None, visibility="private", title="Test obs"):
    r = await client.post("/api/v1/observations/", json={
        "title": title, "date": "2026-08-15", "author": "tester", "text": "obs body",
        "lab_id": lab_id, "visibility": visibility,
    })
    assert r.status_code == 201, r.text
    return r.json()


async def _repost(client, source_type, source_id, target_type="observation", target="personal",
                  lab_id=None, comment=""):
    return await client.post("/api/v1/feed/repost", json={
        "source_type": source_type, "source_id": source_id,
        "target_type": target_type, "target": target,
        "lab_id": lab_id, "comment": comment,
    })


async def _repost_comment(client, comment_id, target_type="observation", target="personal",
                          lab_id=None, comment=""):
    return await client.post("/api/v1/feed/repost-comment", json={
        "comment_id": comment_id, "target_type": target_type, "target": target,
        "lab_id": lab_id, "comment": comment,
    })


async def _repost_count():
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Repost))).scalar()


async def _obs_owned_by(user_id):
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Observation).where(
            Observation.user_id == user_id))).scalar()


async def _repost_event_count():
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Event).where(
            Event.type == "created", Event.meta.has_key("repost_of")))).scalar()


async def _assert_no_side_effects(reposter_id, before):
    assert await _repost_count() == before[0], "создана строка Repost при отказе"
    assert await _obs_owned_by(reposter_id) == before[1], "создана новая запись при отказе"
    assert await _repost_event_count() == before[2], "создано событие created при отказе"


@pytest.mark.asyncio
async def test_repost_foreign_closed_lab_source_to_public_lab_rejected(client):
    owner = await create_test_user("ra_owner1")
    reposter = await create_test_user("ra_reposter1")
    await _login(client, owner.username)
    lab1 = await _create_lab(client, "Zakrytaia L1", is_public=False)
    obs = await _create_obs(client, lab_id=lab1["id"], visibility="lab", title="Closed obs")
    await _login(client, reposter.username)
    lab2 = await _create_lab(client, "Public L2", is_public=True)
    await add_lab_member(lab1["id"], reposter.id)

    before = (await _repost_count(), await _obs_owned_by(reposter.id), await _repost_event_count())
    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=lab2["id"],
                      comment="в публичную")
    assert r.status_code == 403, r.text
    await _assert_no_side_effects(reposter.id, before)


@pytest.mark.asyncio
async def test_repost_own_closed_lab_source_to_public_lab_allowed(client):
    owner = await create_test_user("ra_owner2")
    await _login(client, owner.username)
    lab1 = await _create_lab(client, "Zakrytaia L1b", is_public=False)
    obs = await _create_obs(client, lab_id=lab1["id"], visibility="lab", title="Svoj obs")
    lab2 = await _create_lab(client, "Public L2b", is_public=True)

    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=lab2["id"])
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs is not None
        assert new_obs.visibility == "public"
        assert new_obs.lab_id == lab2["id"]
        ev = (await db.execute(select(Event).where(Event.type == "created",
                                                   Event.meta.has_key("repost_of")))).scalars().first()
        assert ev is not None and ev.visibility == "public"


@pytest.mark.asyncio
async def test_repost_into_personal_private(client):
    owner = await create_test_user("ra_owner3")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs")
    reposter = await create_test_user("ra_reposter3")
    await _login(client, reposter.username)
    r = await _repost(client, "observation", obs["id"], target="personal")
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs.visibility == "private"
        assert new_obs.lab_id is None


@pytest.mark.asyncio
async def test_repost_into_closed_lab(client):
    owner = await create_test_user("ra_owner4")
    reposter = await create_test_user("ra_reposter4")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs 4")
    await _login(client, reposter.username)
    lab = await _create_lab(client, "Zakrytaia L4", is_public=False)
    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=lab["id"])
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs.visibility == "lab"
        assert new_obs.lab_id == lab["id"]


@pytest.mark.asyncio
async def test_repost_not_member_of_target_lab(client):
    owner = await create_test_user("ra_owner5")
    outsider = await create_test_user("ra_outsider5")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs 5")
    lab = await _create_lab(client, "Zakrytaia L5", is_public=False)
    await _login(client, outsider.username)
    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=lab["id"])
    assert r.status_code == 403, r.text


@pytest.mark.asyncio
async def test_repost_foreign_private_entity(client):
    owner = await create_test_user("ra_owner6")
    outsider = await create_test_user("ra_outsider6")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="private", title="Private obs 6")
    await _login(client, outsider.username)
    r = await _repost(client, "observation", obs["id"])
    assert r.status_code == 403, r.text


@pytest.mark.asyncio
async def test_repost_comment_foreign_personal_note_thread_404(client):
    owner = await create_test_user("ra_owner7")
    outsider = await create_test_user("ra_outsider7")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs 7")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "личная заметка", "stance": None})
    assert c.status_code == 200, c.text
    note_id = c.json()["id"]
    reply = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "ответ под заметкой", "parent_id": note_id, "stance": None})
    assert reply.status_code == 200, reply.text
    reply_id = reply.json()["id"]

    await _login(client, outsider.username)
    before = (await _repost_count(), await _obs_owned_by(outsider.id), await _repost_event_count())
    r = await _repost_comment(client, reply_id, target="personal")
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(outsider.id, before)


@pytest.mark.asyncio
async def test_repost_comment_owner_own_note(client):
    owner = await create_test_user("ra_owner8")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs 8")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "своя заметка", "stance": None})
    assert c.status_code == 200, c.text
    r = await _repost_comment(client, c.json()["id"], target="personal")
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_repost_comment_normal_comment(client):
    owner = await create_test_user("ra_owner9")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs 9")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "обычный комментарий", "stance": "confirm"})
    assert c.status_code == 200, c.text
    r = await _repost_comment(client, c.json()["id"], target="personal")
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_repost_comment_foreign_closed_lab_to_public_lab_rejected(client):
    owner = await create_test_user("ra_owner10")
    member = await create_test_user("ra_member10")
    await _login(client, owner.username)
    lab1 = await _create_lab(client, "Zakrytaia L10", is_public=False)
    obs = await _create_obs(client, lab_id=lab1["id"], visibility="lab", title="Closed obs 10")
    await add_lab_member(lab1["id"], member.id)
    await _login(client, member.username)
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "комментарий в закрытой лабе", "stance": "confirm"})
    assert c.status_code == 200, c.text
    lab2 = await _create_lab(client, "Public L10", is_public=True)

    before = (await _repost_count(), await _obs_owned_by(member.id), await _repost_event_count())
    r = await _repost_comment(client, c.json()["id"], target="lab", lab_id=lab2["id"])
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(member.id, before)


@pytest.mark.asyncio
async def test_repost_comment_into_personal_for_member(client):
    owner = await create_test_user("ra_owner11")
    member = await create_test_user("ra_member11")
    await _login(client, owner.username)
    lab1 = await _create_lab(client, "Zakrytaia L11", is_public=False)
    obs = await _create_obs(client, lab_id=lab1["id"], visibility="lab", title="Closed obs 11")
    await add_lab_member(lab1["id"], member.id)
    await _login(client, member.username)
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "комментарий участника", "stance": "neutral"})
    assert c.status_code == 200, c.text
    r = await _repost_comment(client, c.json()["id"], target="personal")
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(member.id, (await _repost_count(), await _obs_owned_by(member.id), await _repost_event_count()))


@pytest.mark.asyncio
async def test_repost_guest_401(client):
    r = await client.post("/api/v1/feed/repost", json={
        "source_type": "observation", "source_id": 1, "target_type": "observation",
        "target": "personal",
    })
    assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_repost_comment_lab_member_nonpublic_record_all_destinations(client):
    owner = await create_test_user("ra_owner_lm")
    member = await create_test_user("ra_member_lm")
    await _login(client, owner.username)
    lab = await _create_lab(client, "Zakrytaia LM", is_public=False)
    obs = await _create_obs(client, lab_id=lab["id"], visibility="lab", title="Lab obs LM")
    await add_lab_member(lab["id"], member.id)
    await _login(client, member.username)
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "коммент в лабе", "stance": None})
    assert c.status_code == 200, c.text
    comment_id = c.json()["id"]
    lab2 = await _create_lab(client, "Public LM2", is_public=True)
    for target, lab_id in [("personal", None), ("lab", lab2["id"]), ("lab", lab["id"])]:
        before = (await _repost_count(), await _obs_owned_by(member.id), await _repost_event_count())
        r = await _repost_comment(client, comment_id, target=target, lab_id=lab_id)
        assert r.status_code == 404, f"{target} lab_id={lab_id}: {r.text}"
        await _assert_no_side_effects(member.id, before)


@pytest.mark.asyncio
async def test_repost_comment_via_link_user_nonpublic_record_404(client):
    from tests.test_open_via_link import _world, _link
    a, b, c, lab, r, n = await _world(client)
    await _link(a.id, n, r)  # n (private) открыта участникам лабы L через связь r
    await _login(client, "ov_a")
    c = await client.post(f"/api/v1/comments/observation/{n}", json={
        "content": "комментарий к приватной через связь", "stance": None})
    assert c.status_code == 200, c.text
    comment_id = c.json()["id"]
    await _login(client, "ov_b")
    before = (await _repost_count(), await _obs_owned_by(b.id), await _repost_event_count())
    rr = await _repost_comment(client, comment_id, target="personal")
    assert rr.status_code == 404, rr.text
    await _assert_no_side_effects(b.id, before)


@pytest.mark.asyncio
async def test_repost_comment_foreign_private_entity_404(client):
    owner = await create_test_user("ra_owner_priv")
    outsider = await create_test_user("ra_outsider_priv")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="private", title="Private obs priv")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "коммент к приватному", "stance": None})
    assert c.status_code == 200, c.text
    await _login(client, outsider.username)
    before = (await _repost_count(), await _obs_owned_by(outsider.id), await _repost_event_count())
    r = await _repost_comment(client, c.json()["id"], target="personal")
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(outsider.id, before)


@pytest.mark.asyncio
async def test_repost_no_expansion_vs_d2cad32(client):
    owner = await create_test_user("ra_owner_delta")
    outsider = await create_test_user("ra_outsider_delta")
    await _login(client, owner.username)
    private_obs = await _create_obs(client, lab_id=None, visibility="private", title="Private delta")
    public_obs = await _create_obs(client, lab_id=None, visibility="public", title="Public delta")
    lab = await _create_lab(client, "Zakrytaia Delta", is_public=False)
    lab_obs = await _create_obs(client, lab_id=lab["id"], visibility="lab", title="Lab obs delta")
    await _login(client, outsider.username)
    # чужое приватное -> 403 (круг не расширен: d2cad32 тоже отклонял)
    assert (await _repost(client, "observation", private_obs["id"])).status_code == 403
    # чужое лабовое, где не участник -> 403
    assert (await _repost(client, "observation", lab_obs["id"])).status_code == 403
    # публичное -> 200
    assert (await _repost(client, "observation", public_obs["id"])).status_code == 200
    # свое приватное -> 200 (свой источник всегда доступен)
    await _login(client, owner.username)
    assert (await _repost(client, "observation", private_obs["id"])).status_code == 200


@pytest.mark.asyncio
async def test_repost_nonexistent_target_lab_404(client):
    owner = await create_test_user("ra_owner_nex")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs nex")
    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=999999)
    assert r.status_code == 404, r.text


@pytest.mark.asyncio
async def test_repost_foreign_public_source_to_public_lab(client):
    owner = await create_test_user("ra_owner_pub")
    reposter = await create_test_user("ra_reposter_pub")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs pub")
    await _login(client, reposter.username)
    lab = await _create_lab(client, "Public Lpub", is_public=True)
    r = await _repost(client, "observation", obs["id"], target="lab", lab_id=lab["id"])
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs.visibility == "public"
        assert new_obs.lab_id == lab["id"]


@pytest.mark.asyncio
async def test_repost_comment_to_public_lab_public_parent(client):
    owner = await create_test_user("ra_owner_cpub")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs cpub")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "обычный комментарий", "stance": "confirm"})
    assert c.status_code == 200, c.text
    lab = await _create_lab(client, "Public Lcpub", is_public=True)
    r = await _repost_comment(client, c.json()["id"], target="lab", lab_id=lab["id"])
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs.visibility == "public"
        assert new_obs.lab_id == lab["id"]


@pytest.mark.asyncio
async def test_repost_comment_root_personal_note_stranger_404(client):
    owner = await create_test_user("ra_owner_note")
    outsider = await create_test_user("ra_outsider_note")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs note")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "корневая личная заметка", "stance": None})
    assert c.status_code == 200, c.text
    note_id = c.json()["id"]
    await _login(client, outsider.username)
    before = (await _repost_count(), await _obs_owned_by(outsider.id), await _repost_event_count())
    r = await _repost_comment(client, note_id, target="personal")
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(outsider.id, before)


@pytest.mark.asyncio
async def test_repost_personal_ignores_lab_id(client):
    owner = await create_test_user("ra_owner_ign")
    reposter = await create_test_user("ra_reposter_ign")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs ign")
    await _login(client, reposter.username)
    closed_lab = await _create_lab(client, "Zakrytaia Ign", is_public=False)
    public_lab = await _create_lab(client, "Public Ign", is_public=True)
    # target=personal + lab_id закрытой лабы — lab_id игнорируется, копия в личное, visibility private
    r = await _repost(client, "observation", obs["id"], target="personal", lab_id=closed_lab["id"])
    assert r.status_code == 200, r.text
    new_id = r.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs = await db.get(Observation, new_id)
        assert new_obs.visibility == "private"
        assert new_obs.lab_id is None
    # target=personal + lab_id публичной лабы — тоже в личное, private
    r2 = await _repost(client, "observation", obs["id"], target="personal", lab_id=public_lab["id"])
    assert r2.status_code == 200, r2.text
    new_id2 = r2.json()["new_id"]
    async with AsyncSessionLocal() as db:
        new_obs2 = await db.get(Observation, new_id2)
        assert new_obs2.visibility == "private"
        assert new_obs2.lab_id is None


@pytest.mark.asyncio
async def test_repost_comment_trashed_record_404(client):
    owner = await create_test_user("ra_owner_trash")
    await _login(client, owner.username)
    obs = await _create_obs(client, lab_id=None, visibility="public", title="Public obs trash")
    c = await client.post(f"/api/v1/comments/observation/{obs['id']}", json={
        "content": "комментарий к удаленному", "stance": None})
    assert c.status_code == 200, c.text
    comment_id = c.json()["id"]
    # мягкое удаление источника
    del_url = _delete_url("observation", obs["id"])
    dr = await client.delete(del_url)
    assert dr.status_code == 204, dr.text
    before = (await _repost_count(), await _obs_owned_by(owner.id), await _repost_event_count())
    r = await _repost_comment(client, comment_id, target="personal")
    assert r.status_code == 404, r.text
    await _assert_no_side_effects(owner.id, before)

