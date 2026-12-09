"""The center agrees with the old badge: the SQL filter gives exactly what the old Python filter gave, and the
endpoints of the center return the same numbers as /comments/unread/summary."""
from collections import defaultdict

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1.comments import _check_entity_access, unread_items
from app.core.lab_access import parent_alive_subquery
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.social import EntityComment, UserCommentSeen
from app.models.user import User
from app.services.entity_access import ENTITY_OWNER_MODELS
from app.services.fork_comments import archived_ids_stmt
from tests.conftest import create_test_user
from tests.test_feed_groups_api import _rec
from tests.test_unread_summary_visibility import _as, _post


async def _reference(db, user):
    """The previous implementation of the unread summary, kept as the yardstick: it loads every comment."""
    seen_rows = (await db.execute(
        select(UserCommentSeen.entity_type, UserCommentSeen.entity_id, UserCommentSeen.seen_at)
        .where(UserCommentSeen.user_id == user.id)
    )).all()
    seen_map = {(r.entity_type, r.entity_id): r.seen_at for r in seen_rows}
    all_comments = (await db.execute(
        select(EntityComment)
        .where(EntityComment.author_id != user.id,
                EntityComment.id.not_in(archived_ids_stmt()),
                parent_alive_subquery(EntityComment.entity_type, EntityComment.entity_id))
        .order_by(EntityComment.created_at.desc())
    )).scalars().all()
    groups = defaultdict(list)
    my_comment_ids = {
        c.id for c in (await db.execute(
            select(EntityComment).where(EntityComment.author_id == user.id,
                                        EntityComment.id.not_in(archived_ids_stmt()))
        )).scalars().all()
    }
    my_entities = {}
    for etype, model in ENTITY_OWNER_MODELS.items():
        my_entities[etype] = set((await db.execute(select(model.id).where(model.user_id == user.id))).scalars().all())
    for c in all_comments:
        key = (c.entity_type, c.entity_id)
        if not (c.entity_id in my_entities.get(c.entity_type, set()) or c.parent_id in my_comment_ids):
            continue
        seen_at = seen_map.get(key)
        if seen_at and c.created_at <= seen_at:
            continue
        groups[key].append(c)
    out = []
    for (etype, eid), comments in groups.items():
        try:
            await _check_entity_access(db, etype, eid, user)
        except HTTPException:
            continue
        out.append((etype, eid, len(comments), comments[0].content[:80]))
    return sorted(out)


@pytest.mark.asyncio
async def test_the_sql_filter_gives_the_same_unread_as_the_old_python_filter(client):
    a = await create_test_user("nq_a")
    b = await create_test_user("nq_b")
    await create_test_user("nq_c")
    o1 = await _rec("observation", a.id, visibility="public", title="NQ-1")
    o2 = await _rec("observation", b.id, visibility="public", title="NQ-2")
    await _as(client, "nq_b")
    b1 = await _post(client, "observation", o1, "b on o1")
    await _as(client, "nq_c")
    await _post(client, "observation", o1, "c on o1")
    c2 = await _post(client, "observation", o2, "c on o2")
    await _as(client, "nq_a")
    await _post(client, "observation", o1, "a reply to b", parent_id=b1)
    await _post(client, "observation", o2, "a on o2, a stranger there")
    await _as(client, "nq_b")
    await _post(client, "observation", o2, "b reply to c", parent_id=c2)
    await _as(client, "nq_a")
    r = await client.post(app.url_path_for("mark_seen", entity_type="observation", entity_id=o1))
    assert r.status_code == 200, r.text
    await _as(client, "nq_c")
    await _post(client, "observation", o1, "c again")
    async with AsyncSessionLocal() as db:
        users = (await db.execute(select(User).where(User.username.in_(["nq_a", "nq_b", "nq_c"])))).scalars().all()
        assert len(users) == 3
        nonempty = 0
        for u in users:
            old = await _reference(db, u)
            new = sorted((i.entity_type, i.entity_id, i.count, i.last_content) for i in await unread_items(db, u))
            assert new == old, (u.username, old, new)
            nonempty += bool(old)
        assert nonempty == 3  # the scenario really exercises the filter for everyone


@pytest.mark.asyncio
async def test_the_center_endpoints_agree_with_the_old_badge(client):
    a = await create_test_user("nr_a")
    await create_test_user("nr_b")
    eid = await _rec("observation", a.id, visibility="public", title="NR-1")
    await _as(client, "nr_b")
    await _post(client, "observation", eid, "hello")
    await _post(client, "observation", eid, "hello again")
    await _as(client, "nr_a")
    old = (await client.get(app.url_path_for("unread_summary"))).json()
    assert sum(i["count"] for i in old) == 2
    r = await client.get("/api/v1/notifications/count")
    assert r.status_code == 200, r.text
    assert r.json() == {"total": 2, "kinds": {"comments": 2}}
    r = await client.get("/api/v1/notifications")
    groups = r.json()["groups"]
    assert [g["kind"] for g in groups] == ["comments"] and groups[0]["count"] == 2
    assert groups[0]["items"][0]["entity_id"] == eid and groups[0]["items"][0]["title"] == "NR-1"
    # a person nobody wrote to has an empty center
    await _as(client, "nr_b")
    assert (await client.get("/api/v1/notifications/count")).json() == {"total": 0, "kinds": {}}


@pytest.mark.asyncio
async def test_the_center_needs_a_signed_in_person(client):
    client.cookies.clear()
    assert (await client.get("/api/v1/notifications/count")).status_code in (401, 403)
    assert (await client.get("/api/v1/notifications")).status_code in (401, 403)
