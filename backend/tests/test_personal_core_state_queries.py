"""Состояние личного ядра: число запросов не растет с числом связей, а права на соседей прежние."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import event, func
from sqlalchemy.engine import Engine

from app.core.entity_registry import ENTITY_MODELS
from app.db.session import AsyncSessionLocal
from app.models.entities import EntityHypothesis, Link, Observation
from app.models.social import Lab
from tests.conftest import add_lab_member, create_test_user
from tests.test_personal_cores_api import _assign, _create_entity, _login, _state


@contextmanager
def _sql():
    seen = []

    def on_execute(conn, cursor, statement, *args):
        seen.append(statement.lower())
    event.listen(Engine, "before_cursor_execute", on_execute)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", on_execute)


async def _lab(owner_id, slug, member_id=None):
    async with AsyncSessionLocal() as db:
        lab = Lab(owner_id=owner_id, name=slug, slug=slug)
        db.add(lab)
        await db.commit()
        lab_id = lab.id
    if member_id is not None:
        await add_lab_member(lab_id, member_id)
    return lab_id


async def _observation(user_id, visibility="public", lab_id=None, trashed=False):
    async with AsyncSessionLocal() as db:
        row = Observation(user_id=user_id, date="2026-11-30", author="a", title="T", slug=uuid4().hex, text="x",
                          visibility=visibility,
                          lab_id=lab_id, deleted_at=func.now() if trashed else None)
        db.add(row)
        await db.commit()
        return row.id


async def _link(user_id, source, target):
    async with AsyncSessionLocal() as db:
        db.add(Link(user_id=user_id, from_type=source[0], from_id=source[1],
                    to_type=target[0], to_id=target[1], link_type="связано"))
        await db.commit()


async def _measure(client, user, count, *, assign, neighbor_owner=None, neighbor_visibility="public"):
    core = await _observation(user.id)
    for _ in range(count):
        nid = await _observation((neighbor_owner or user).id, neighbor_visibility)
        await _link(user.id, ("observation", core), ("observation", nid))
    if assign:
        assert (await _assign(client, "observation", core)).status_code == 200
    with _sql() as seen:
        response = await _state(client, "observation", core)
    assert response.status_code == 200, response.text
    assert seen, "счетчик запросов не подключен"
    return response.json(), seen


@pytest.mark.asyncio
async def test_unassigned_state_does_not_look_at_neighbors(client):
    user = await create_test_user("q_unassigned")
    await _login(client, user.username)
    few, few_sql = await _measure(client, user, 1, assign=False)
    many, many_sql = await _measure(client, user, 12, assign=False)
    assert few == many == {"is_personal_core": False, "is_personal_core_pending": False}
    assert len(many_sql) == len(few_sql), (len(few_sql), len(many_sql))
    assert not [q for q in many_sql if "from links" in q]


@pytest.mark.asyncio
async def test_assigned_queries_do_not_grow_with_neighbors(client):
    user = await create_test_user("q_assigned")
    await _login(client, user.username)
    few, few_sql = await _measure(client, user, 2, assign=True)
    many, many_sql = await _measure(client, user, 20, assign=True)
    assert few == many == {"is_personal_core": True, "is_personal_core_pending": False}
    assert len(many_sql) == len(few_sql), (len(few_sql), len(many_sql))


@pytest.mark.asyncio
async def test_hidden_neighbors_cost_one_query_per_type(client):
    user = await create_test_user("q_hidden")
    other = await create_test_user("q_hidden_owner")
    await _login(client, user.username)
    hidden = {"assign": True, "neighbor_owner": other, "neighbor_visibility": "private"}
    few, few_sql = await _measure(client, user, 2, **hidden)
    many, many_sql = await _measure(client, user, 20, **hidden)
    assert few == many == {"is_personal_core": True, "is_personal_core_pending": True}
    assert len(many_sql) == len(few_sql), (len(few_sql), len(many_sql))


CASES = {  # кто сосед -> ждет ли назначение связей
    "own_private": False, "own_trashed": True,
    "foreign_public": False, "foreign_public_incoming": False, "foreign_public_trashed": True,
    "foreign_private": True, "foreign_private_in_my_lab": True,
    "lab_where_member": False, "lab_where_stranger": True, "lab_without_lab_id": True,
    "missing_record": True,
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(CASES))
async def test_visibility_of_the_only_neighbor(client, case):
    user = await create_test_user(f"v_{case}")
    other = await create_test_user(f"o_{case}")
    await _login(client, user.username)
    core = await _observation(user.id)
    if case == "own_private":
        nid = await _observation(user.id, "private")
    elif case == "own_trashed":
        nid = await _observation(user.id, trashed=True)
    elif case.startswith("foreign_public"):
        nid = await _observation(other.id, trashed=case.endswith("trashed"))
    elif case == "foreign_private":
        nid = await _observation(other.id, "private")
    elif case == "foreign_private_in_my_lab":
        nid = await _observation(other.id, "private", await _lab(other.id, case, user.id))
    elif case == "lab_where_member":
        nid = await _observation(other.id, "lab", await _lab(other.id, case, user.id))
    elif case == "lab_where_stranger":
        nid = await _observation(other.id, "lab", await _lab(other.id, case))
    elif case == "lab_without_lab_id":
        nid = await _observation(other.id, "lab")
    else:
        nid = 999999
    ends = [("observation", core), ("observation", nid)]
    await _link(user.id, *(reversed(ends) if case.endswith("incoming") else ends))
    assert (await _assign(client, "observation", core)).status_code == 200
    state = (await _state(client, "observation", core)).json()
    assert state["is_personal_core_pending"] is CASES[case], state


@pytest.mark.asyncio
@pytest.mark.parametrize("neighbor_type", list(ENTITY_MODELS))
async def test_every_neighbor_type_counts_after_a_hidden_one(client, neighbor_type):
    """Скрытый сосед другого типа не обрывает поиск."""
    user = await create_test_user(f"t_{neighbor_type}")
    other = await create_test_user(f"to_{neighbor_type}")
    await _login(client, other.username)
    shown = await _create_entity(client, neighbor_type)
    hidden_type = "question" if neighbor_type != "question" else "task"
    hidden = await _create_entity(client, hidden_type, visibility="private")
    await _login(client, user.username)
    core = await _observation(user.id)
    await _link(user.id, ("observation", core), (hidden_type, hidden["id"]))
    await _link(user.id, ("observation", core), (neighbor_type, shown["id"]))
    assert (await _assign(client, "observation", core)).status_code == 200
    state = (await _state(client, "observation", core)).json()
    assert state["is_personal_core_pending"] is False, state


@pytest.mark.asyncio
@pytest.mark.parametrize("visibility, pending", [("public", False), ("private", True)])
async def test_competing_hypothesis_seen_from_the_question(client, visibility, pending):
    user = await create_test_user(f"h_{visibility}")
    other = await create_test_user(f"ho_{visibility}")
    await _login(client, other.username)
    hypothesis = await _create_entity(client, "hypothesis", visibility=visibility)
    await _login(client, user.username)
    question = await _create_entity(client, "question")
    async with AsyncSessionLocal() as db:
        db.add(EntityHypothesis(parent_type="question", parent_id=question["id"], hypothesis_id=hypothesis["id"]))
        await db.commit()
    assert (await _assign(client, "question", question["id"])).status_code == 200
    state = (await _state(client, "question", question["id"])).json()
    assert state["is_personal_core_pending"] is pending, state
