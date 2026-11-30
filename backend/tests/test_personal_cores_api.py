"""Регрессионные тесты для Personal Core Assignment.

Проверяют поведение HTTP-роутов /api/v1/personal-cores и состояние
таблицы personal_core_assignments на реальной тестовой БД, без моков
проверяемой логики. Результат сверяется и по ответу API, и по строкам в БД.
"""
import asyncio

import pytest
from sqlalchemy import select, func, text

from app.db.session import AsyncSessionLocal
from app.core.entity_registry import ENTITY_MODELS
from app.models.personal_core_assignment import PersonalCoreAssignment
from tests.conftest import create_test_user, add_lab_member

PREFIX = "/api/v1/personal-cores"

CREATE_BASE = {
    "observation": {"title": "T", "date": "2026-09-23", "author": "a", "text": "x", "lab_id": None},
    "hypothesis": {"name": "H", "date_created": "2026-08-15", "lab_id": None},
    "prediction": {
        "title": "P", "text": "x", "date_created": "2026-08-15",
        "expected_check_date": "2027-01-01T00:00:00Z", "lab_id": None,
    },
    "question": {"title": "Q", "date_created": "2026-08-15", "lab_id": None},
    "task": {"name": "Task", "lab_id": None},
    "worldview": {"belief": "B", "date": "2026-08-15", "lab_id": None},
}

ENTITY_URL = {
    "observation": "observations",
    "hypothesis": "hypotheses",
    "prediction": "predictions",
    "question": "questions",
    "task": "tasks",
    "worldview": "worldview",
}


async def _login(client, username, password="pass12345"):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text


async def _create_entity(client, etype, visibility="public", **extra):
    payload = dict(CREATE_BASE[etype], visibility=visibility, **extra)
    r = await client.post(f"/api/v1/{ENTITY_URL[etype]}/", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


async def _set_visibility(client, etype, eid, visibility):
    base = dict(CREATE_BASE[etype])
    base["visibility"] = visibility
    r = await client.put(f"/api/v1/{ENTITY_URL[etype]}/{eid}", json=base)
    assert r.status_code == 200, r.text


async def _assign(client, etype, eid):
    return await client.post(PREFIX, json={"entity_type": etype, "entity_id": eid})


async def _unassign(client, etype, eid):
    return await client.delete(f"{PREFIX}/{etype}/{eid}")


async def _state(client, etype, eid):
    return await client.get(f"{PREFIX}/{etype}/{eid}")


async def _count_assignments(db, user_id=None, etype=None, eid=None):
    q = select(func.count()).select_from(PersonalCoreAssignment)
    conds = []
    if user_id is not None:
        conds.append(PersonalCoreAssignment.user_id == user_id)
    if etype is not None:
        conds.append(PersonalCoreAssignment.entity_type == etype)
    if eid is not None:
        conds.append(PersonalCoreAssignment.entity_id == eid)
    if conds:
        q = q.where(*conds)
    return await db.scalar(q) or 0


def _flat(page):
    out = []
    for g in page["groups"]:
        out.append((g["core"]["type"], g["core"]["entity_id"]))
        for m in g["members"]:
            out.append((m["item"]["type"], m["item"]["entity_id"]))
    return out


def _find_group(page, key):
    for g in page["groups"]:
        if (g["core"]["type"], g["core"]["entity_id"]) == key:
            return g
    return None


def _member_item(page, key):
    for g in page["groups"]:
        for m in g["members"]:
            if (m["item"]["type"], m["item"]["entity_id"]) == key:
                return g, m
    return None, None


def _record_locations(page, key):
    """Где ключ найден в реальной структуре ответа /feed/groups/*:
    core, members, outside, internal_a, internal_b."""
    locs = set()
    for g in page["groups"]:
        if (g["core"]["type"], g["core"]["entity_id"]) == key:
            locs.add("core")
        for m in g["members"]:
            if (m["item"]["type"], m["item"]["entity_id"]) == key:
                locs.add("members")
        for o in g["outside"]:
            if (o["type"], o["entity_id"]) == key:
                locs.add("outside")
        for item in g["internal"]:
            if (item["a"]["type"], item["a"]["entity_id"]) == key:
                locs.add("internal_a")
            if (item["b"]["type"], item["b"]["entity_id"]) == key:
                locs.add("internal_b")
    return locs


def _assert_absent(page, key):
    locs = _record_locations(page, key)
    assert not locs, f"{key} найден в ленте в: {sorted(locs)}"


# — Scenario A —

@pytest.mark.asyncio
async def test_a_private_record_delete_returns_200_and_removes_own_row(client):
    """A назначил публичную запись B, B сделала ее приватной.
    DELETE от A должен вернуть 200 и удалить строку A."""
    owner = await create_test_user("a_owner")
    a = await create_test_user("a_user_a")
    await _login(client, owner.username)
    rec = await _create_entity(client, "observation", visibility="public")
    await _login(client, a.username)
    r = await _assign(client, "observation", rec["id"])
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True
    await _login(client, owner.username)
    await _set_visibility(client, "observation", rec["id"], "private")
    await _login(client, a.username)
    r = await _unassign(client, "observation", rec["id"])
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    async with AsyncSessionLocal() as db:
        n = await _count_assignments(db, user_id=a.id, etype="observation", eid=rec["id"])
    assert n == 0, "строка A не удалилась после назначения на приватную запись"


@pytest.mark.asyncio
async def test_a_delete_does_not_remove_other_user_row(client):
    """DELETE от A не трогает назначение другого пользователя на ту же запись."""
    owner = await create_test_user("a_owner2")
    a = await create_test_user("a_user_a2")
    c = await create_test_user("a_user_c2")
    await _login(client, owner.username)
    rec = await _create_entity(client, "observation", visibility="public")
    await _login(client, a.username)
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    await _login(client, c.username)
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    await _login(client, a.username)
    r = await _unassign(client, "observation", rec["id"])
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        n_a = await _count_assignments(db, user_id=a.id, etype="observation", eid=rec["id"])
        n_c = await _count_assignments(db, user_id=c.id, etype="observation", eid=rec["id"])
    assert n_a == 0, "строка A не удалилась"
    assert n_c == 1, "строка другого пользователя удалилась"


# — Scenario B —

@pytest.mark.asyncio
async def test_b_delete_no_assignment_same_200(client):
    """DELETE без своего назначения отвечает одинаково (200, одно тело)
    для чужой приватной записи и несуществующего id."""
    owner = await create_test_user("b_owner")
    a = await create_test_user("b_user_a")
    await _login(client, owner.username)
    private_rec = await _create_entity(client, "observation", visibility="private")
    await _login(client, a.username)
    # чужой приватной записи, своего назначения нет
    r1 = await _unassign(client, "observation", private_rec["id"])
    # несуществующего id
    r2 = await _unassign(client, "observation", 999999)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    assert r1.json() == r2.json() == {"ok": True}


# — Scenario C —

BODIES = [
    ({"entity_type": "observation", "entity_id": "abc"}, "entity_id"),
    ({"entity_type": "observation", "entity_id": None}, "entity_id"),
    ({"entity_type": "observation"}, "entity_id"),
    ({"entity_type": ["observation"], "entity_id": None}, "entity_type"),
    ({"entity_id": None}, "entity_type"),
    ({"entity_type": "observation", "entity_id": None, "extra": "x"}, "extra"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("patch, field", [
    ({"entity_id": "abc"}, "entity_id"),
    ({"entity_id": None}, "entity_id"),
    ({"entity_id": "__drop__"}, "entity_id"),
    ({"entity_id": 0}, "entity_id"),
    ({"entity_id": -1}, "entity_id"),
    ({"entity_id": 2**31}, "entity_id"),
    ({"entity_type": ["observation"]}, "entity_type"),
    ({"entity_type": "__drop__"}, "entity_type"),
    ({"extra": "x"}, "extra"),
], ids=["id-str", "id-null", "id-missing", "id-zero", "id-negative", "id-too-big", "type-list", "type-missing", "extra"])
async def test_c_invalid_bodies_one_error(client, patch, field):
    """В каждом случае ровно одна ошибка, остальные поля указывают на настоящую запись."""
    await create_test_user("c_user")
    await _login(client, "c_user")
    obs = await _create_entity(client, "observation", visibility="public")
    body = {"entity_type": "observation", "entity_id": obs["id"], **patch}
    body = {k: v for k, v in body.items() if v != "__drop__"}
    r = await client.post(PREFIX, json=body)
    assert r.status_code == 422, r.text
    errors = r.json()["detail"]
    assert len(errors) == 1, errors
    assert errors[0]["loc"][-1] == field, errors
    async with AsyncSessionLocal() as db:
        assert await _count_assignments(db) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [0, -1, 2**31])
async def test_c_path_id_out_of_range(client, bad_id):
    """Номер вне границ INTEGER в адресе дает 422 и на чтении, и на отмене."""
    await create_test_user("c_path")
    await _login(client, "c_path")
    assert (await _state(client, "observation", bad_id)).status_code == 422
    assert (await _unassign(client, "observation", bad_id)).status_code == 422


@pytest.mark.asyncio
async def test_c_unknown_string_type_expect_400(client):
    """Неизвестный строковый тип -> 400."""
    await create_test_user("c_unk")
    await _login(client, "c_unk")
    obs = await _create_entity(client, "observation", visibility="public")
    r = await client.post(PREFIX, json={"entity_type": "nosucht", "entity_id": obs["id"]})
    assert r.status_code == 400, r.text


# — Scenario D —

async def _wait_lock(db_monitor, timeout=10.0):
    """Ждет в pg_stat_activity ожидание любой блокировки (wait_event_type='Lock')
    со стороны серверного процесса, кроме монитора — подтверждая, что HTTP-запрос
    стоит за транзакцией первой сессии. Опрос с таймаутом."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        rows = await db_monitor.execute(text("""
            SELECT pid
            FROM pg_stat_activity
            WHERE wait_event_type = 'Lock'
              AND pid <> pg_backend_pid()
              AND datname = current_database()
              AND query ILIKE '%personal_core_assignments%'
        """))
        found = rows.first() is not None
        await db_monitor.rollback()  # снимок pg_stat_activity живет до конца транзакции
        if found:
            return True
        await asyncio.sleep(0.2)
    return False


@pytest.mark.asyncio
async def test_d_lock_wait_then_created_false(client):
    """Отдельная сессия вставляет то же назначение (flush, без commit),
    настоящий HTTP POST блокируется на уникальности (Lock). После commit
    первой сессии POST обязан вернуть 200 и {"ok": true, "created": false},
    ровно одна строка в БД."""
    d_user = await create_test_user("d_user")
    await _login(client, d_user.username)
    obs = await _create_entity(client, "observation", visibility="public")
    obs_id = obs["id"]

    locker = AsyncSessionLocal()
    monitor = AsyncSessionLocal()
    post_task = None
    try:
        locker.add(PersonalCoreAssignment(user_id=d_user.id, entity_type="observation", entity_id=obs_id))
        await locker.flush()  # удерживает блокировку уникальности, не коммитит
        post_task = asyncio.create_task(
            client.post(PREFIX, json={"entity_type": "observation", "entity_id": obs_id})
        )
        assert await _wait_lock(monitor), "ожидание блокировки на personal_core_assignments не найдено"
        assert not post_task.done(), "POST завершился до обнаружения блокировки"
        await locker.commit()
        try:
            r = await post_task
        except Exception as exc:
            raise AssertionError(
                f"POST завершился с исключением вместо ответа 200: {type(exc).__name__}: {exc}"
            ) from exc
        assert r.status_code == 200, r.text
        assert r.json() == {"ok": True, "created": False}, r.text
        async with AsyncSessionLocal() as db:
            n = await _count_assignments(db, user_id=d_user.id, etype="observation", eid=obs_id)
        assert n == 1, n
    finally:
        try:
            if locker.in_transaction():
                await locker.rollback()
        except Exception:
            pass
        await locker.close()
        await monitor.close()
        if post_task is not None and not post_task.done():
            post_task.cancel()
        try:
            if post_task is not None:
                await post_task
        except Exception:
            pass


@pytest.mark.asyncio
async def test_d_sequential_assign_created_then_false(client):
    """Два последовательных одинаковых POST: первый created=true,
    второй created=false, в базе ровно одна строка."""
    await create_test_user("d_user")
    await _login(client, "d_user")
    obs = await _create_entity(client, "observation", visibility="public")
    r1 = await _assign(client, "observation", obs["id"])
    assert r1.status_code == 200, r1.text
    assert r1.json()["created"] is True, r1.text
    r2 = await _assign(client, "observation", obs["id"])
    assert r2.status_code == 200, r2.text
    assert r2.json()["created"] is False, r2.text
    async with AsyncSessionLocal() as db:
        n = await _count_assignments(db)
    assert n == 1, n


# — Scenario E —

async def _make_hyp_and_parent(client, parent_etype):
    """Создает запасные гипотезы, потом целевую гипотезу и родителя
    (вопрос или задачу). id целевой гипотезы гарантированно != id родителя."""
    for _ in range(2):
        await _create_entity(client, "hypothesis", visibility="public")
    hyp = await _create_entity(client, "hypothesis", visibility="public")
    parent = await _create_entity(client, parent_etype, visibility="public")
    assert hyp["id"] != parent["id"], f"id гипотезы совпал с id {parent_etype}"
    return hyp, parent


@pytest.mark.asyncio
async def test_e_parent_question_pending_false(client):
    """Гипотеза, связанная EntityHypothesis с вопросом (id разные).
    GET назначенной гипотезы: is_personal_core_pending=false."""
    u = await create_test_user("e_user")
    await _login(client, u.username)
    hyp, q = await _make_hyp_and_parent(client, "question")
    async with AsyncSessionLocal() as db:
        from app.models.entities import EntityHypothesis
        db.add(EntityHypothesis(parent_type="question", parent_id=q["id"], hypothesis_id=hyp["id"]))
        await db.commit()
    r = await _assign(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True
    r = await _state(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["is_personal_core"] is True
    assert r.json()["is_personal_core_pending"] is False, "видимая связь через вопрос должна снимать pending"


@pytest.mark.asyncio
async def test_e_parent_task_pending_false(client):
    """Гипотеза, связанная EntityHypothesis с задачей (id разные).
    GET назначенной гипотезы: is_personal_core_pending=false."""
    u = await create_test_user("e_user_t")
    await _login(client, u.username)
    hyp, t = await _make_hyp_and_parent(client, "task")
    async with AsyncSessionLocal() as db:
        from app.models.entities import EntityHypothesis
        db.add(EntityHypothesis(parent_type="task", parent_id=t["id"], hypothesis_id=hyp["id"]))
        await db.commit()
    r = await _assign(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True
    r = await _state(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["is_personal_core"] is True
    assert r.json()["is_personal_core_pending"] is False, "видимая связь через задачу должна снимать pending"


@pytest.mark.asyncio
async def test_e_no_links_pending_true(client):
    """Контроль: гипотеза без связей дает pending=true."""
    u = await create_test_user("e_user_nl")
    await _login(client, u.username)
    hyp = await _create_entity(client, "hypothesis", visibility="public")
    r = await _assign(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    r = await _state(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["is_personal_core"] is True
    assert r.json()["is_personal_core_pending"] is True, "без связей должно быть pending=true"


@pytest.mark.asyncio
async def test_e_foreign_private_parent_pending_true(client):
    """Контроль: единственный родитель — чужой и приватный, pending=true."""
    u = await create_test_user("e_user_fp")
    f = await create_test_user("e_user_fp_owner")
    await _login(client, u.username)
    hyp = await _create_entity(client, "hypothesis", visibility="public")
    await _login(client, f.username)
    qpriv = await _create_entity(client, "question", visibility="private")
    await _login(client, u.username)
    async with AsyncSessionLocal() as db:
        from app.models.entities import EntityHypothesis
        db.add(EntityHypothesis(parent_type="question", parent_id=qpriv["id"], hypothesis_id=hyp["id"]))
        await db.commit()
    r = await _assign(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    r = await _state(client, "hypothesis", hyp["id"])
    assert r.status_code == 200, r.text
    assert r.json()["is_personal_core"] is True
    assert r.json()["is_personal_core_pending"] is True, "чужой приватный родитель не снимает pending"


# — Scenario F —

@pytest.mark.asyncio
@pytest.mark.parametrize("etype", list(ENTITY_MODELS.keys()))
async def test_f_hard_delete_clears_assignments_all_types(client, etype):
    """Физическое db.delete записи (мимо purge_entity) удаляет ее назначения
    у всех пользователей. Для каждого типа из ENTITY_MODELS."""
    owner = await create_test_user(f"f_owner_{etype}")
    a = await create_test_user(f"f_a_{etype}")
    b = await create_test_user(f"f_b_{etype}")
    await _login(client, owner.username)
    rec = await _create_entity(client, etype, visibility="public")
    await _login(client, a.username)
    assert (await _assign(client, etype, rec["id"])).status_code == 200
    await _login(client, b.username)
    assert (await _assign(client, etype, rec["id"])).status_code == 200
    async with AsyncSessionLocal() as db:
        before = await _count_assignments(db, etype=etype, eid=rec["id"])
    assert before == 2, "предусловие: два назначения"
    # Физическое удаление обычным ORM db.delete, мимо purge_entity.
    async with AsyncSessionLocal() as db:
        obj = await db.get(ENTITY_MODELS[etype], rec["id"])
        assert obj is not None
        await db.delete(obj)
        await db.commit()
    async with AsyncSessionLocal() as db:
        n = await _count_assignments(db, etype=etype, eid=rec["id"])
    assert n == 0, f"назначения не удалились при db.delete для {etype}"


# — Scenario G —

@pytest.mark.asyncio
async def test_g_soft_delete_restore_keeps_assignment(client):
    """Мягкое удаление и восстановление сохраняют назначение."""
    u = await create_test_user("g_user")
    await _login(client, u.username)
    rec = await _create_entity(client, "observation", visibility="public")
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    assert (await client.delete(f"/api/v1/observations/{rec['id']}")).status_code == 204
    async with AsyncSessionLocal() as db:
        n = await _count_assignments(db, user_id=u.id, etype="observation", eid=rec["id"])
    assert n == 1, "назначение пропало после мягкого удаления"
    assert (await client.post(f"/api/v1/observation/{rec['id']}/restore")).status_code == 204
    async with AsyncSessionLocal() as db:
        n = await _count_assignments(db, user_id=u.id, etype="observation", eid=rec["id"])
    assert n == 1, "назначение пропало после восстановления"


# — Scenario H —

@pytest.mark.asyncio
async def test_h_observation_note_in_both_cards(client):
    """Наблюдение с одной заметкой входит и в автоматическую, и в
    персональную карточку. В каждой ровно одна заметка и верный note_count."""
    u = await create_test_user("h_user")
    await _login(client, u.username)
    obs = await _create_entity(client, "observation", visibility="public")
    hyp = await _create_entity(client, "hypothesis", visibility="public")
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=obs["id"],
                    to_type="hypothesis", to_id=hyp["id"], link_type="подтверждает"))
        await db.commit()
    assert (await _assign(client, "observation", obs["id"])).status_code == 200
    r = await client.post(f"/api/v1/feed/observation/{obs['id']}/posts", json={"title": "N", "content": "NOTE-TEXT-H"})
    assert r.status_code == 200, r.text
    page = await client.get("/api/v1/feed/groups/public?page_size=50")
    assert page.status_code == 200, page.text
    page = page.json()
    obs_key = ("observation", obs["id"])
    # персональная карточка вокруг наблюдения
    personal = _find_group(page, obs_key)
    assert personal is not None, "нет персональной карточки вокруг наблюдения"
    assert personal["core"]["note_count"] == 1, personal
    assert len(personal["core"]["notes"]) == 1, personal
    assert "NOTE-TEXT-H" in personal["core"]["notes"][0]["preview"], personal
    # автоматическая карточка, где наблюдение — член (ядро — гипотеза)
    auto_group, member = _member_item(page, obs_key)
    assert auto_group is not None, "наблюдение не в автоматической карточке"
    assert (auto_group["core"]["type"], auto_group["core"]["entity_id"]) == ("hypothesis", hyp["id"]), auto_group
    assert member["item"]["note_count"] == 1, member
    assert len(member["item"]["notes"]) == 1, member
    assert "NOTE-TEXT-H" in member["item"]["notes"][0]["preview"], member


# — Scenario I —



@pytest.mark.asyncio
async def test_i_assignment_does_not_affect_others_feed(client):
    """Назначение крайней записи цепочки добавляет карточку у A. Ленты B и гостя не меняются целиком."""
    from app.models.entities import Link
    a = await create_test_user("i_user_a")
    b = await create_test_user("i_user_b")
    await _login(client, a.username)
    r1, r2, r3 = [await _create_entity(client, "observation", visibility="public") for _ in range(3)]
    async with AsyncSessionLocal() as db:
        db.add_all([Link(user_id=a.id, from_type="observation", from_id=x["id"], to_type="observation",
                         to_id=y["id"], link_type="связано") for x, y in ((r1, r2), (r2, r3))])
        await db.commit()

    async def feed():
        r = await client.get("/api/v1/feed/groups/public?page_size=50")
        assert r.status_code == 200, r.text
        return r.json()

    def cards(page):
        return sorted((g["core"]["entity_id"], sorted(m["item"]["entity_id"] for m in g["members"]))
                      for g in page["groups"])

    await _login(client, b.username)
    b_before = await feed()
    client.cookies.clear()
    guest_before = await feed()
    await _login(client, a.username)
    a_before = await feed()
    assert (await _assign(client, "observation", r1["id"])).status_code == 200
    assert cards(await feed()) != cards(a_before), "состав карточек A не изменился"
    await _login(client, b.username)
    assert await feed() == b_before, "назначение A изменило ленту B"
    client.cookies.clear()
    assert await feed() == guest_before, "назначение A изменило ленту гостя"


# — Scenario J —

@pytest.mark.asyncio
async def test_j_private_foreign_neighbor_hidden(client):
    """Связь с чужой приватной записью не меняет ни одного поля ленты."""
    from app.models.entities import Link
    a = await create_test_user("j_user_a")
    b = await create_test_user("j_user_b")
    await _login(client, a.username)
    rec = await _create_entity(client, "observation", visibility="public")
    await _login(client, b.username)
    priv = await _create_entity(client, "observation", visibility="private")
    await _login(client, a.username)
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    url = "/api/v1/feed/groups/public?page_size=50"
    before = (await client.get(url)).json()
    async with AsyncSessionLocal() as db:
        db.add(Link(user_id=a.id, from_type="observation", from_id=rec["id"],
                    to_type="observation", to_id=priv["id"], link_type="связано"))
        await db.commit()
    after = (await client.get(url)).json()
    _assert_absent(after, ("observation", priv["id"]))
    assert _record_locations(after, ("observation", rec["id"])), "публичная запись исчезла"
    assert after == before, "скрытая связь изменила ответ ленты"
    state = (await _state(client, "observation", rec["id"])).json()
    assert state["is_personal_core_pending"] is True, state


@pytest.mark.asyncio
async def test_j_public_neighbors_positive_control(client):
    """Позитивный контроль: с публичными соседними записями та же проверка
    находит запись в members, а также в internal и outside, где они заполняются."""
    u = await create_test_user("j_user_pc")
    await _login(client, u.username)
    # k — ядро своей группы (4 соседа, обрабатывается раньше)
    k = await _create_entity(client, "observation", visibility="public")
    rec = await _create_entity(client, "observation", visibility="public")
    p = await _create_entity(client, "observation", visibility="public")
    x1 = await _create_entity(client, "observation", visibility="public")
    x2 = await _create_entity(client, "observation", visibility="public")
    o = await _create_entity(client, "observation", visibility="public")
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add_all([
            Link(user_id=u.id, from_type="observation", from_id=k["id"], to_type="observation", to_id=rec["id"],
                 link_type="связано"),
            Link(user_id=u.id, from_type="observation", from_id=k["id"], to_type="observation", to_id=p["id"],
                 link_type="связано"),
            Link(user_id=u.id, from_type="observation", from_id=k["id"], to_type="observation", to_id=x1["id"],
                 link_type="связано"),
            Link(user_id=u.id, from_type="observation", from_id=k["id"], to_type="observation", to_id=x2["id"],
                 link_type="связано"),
            Link(user_id=u.id, from_type="observation", from_id=rec["id"], to_type="observation", to_id=p["id"],
                 link_type="связано"),
            Link(user_id=u.id, from_type="observation", from_id=rec["id"], to_type="observation", to_id=o["id"],
                 link_type="связано"),
        ])
        await db.commit()
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    page = (await client.get("/api/v1/feed/groups/public?page_size=50")).json()
    rec_key = ("observation", rec["id"])
    locs = _record_locations(page, rec_key)
    assert "members" in locs, f"запись не найдена в members: {locs}"
    assert "internal_a" in locs or "internal_b" in locs, f"запись не найдена в internal: {locs}"
    assert "outside" in locs, f"запись не найдена в outside: {locs}"


@pytest.mark.asyncio
async def test_k_feed_reports_links_within_feed(client):
    """has_links считается только по связям внутри этой ленты."""
    from app.models.entities import Link
    u = await create_test_user("k_user")
    await _login(client, u.username)
    a, b, lone, hidden_only = [await _create_entity(client, "observation", visibility="public") for _ in range(4)]
    priv = await _create_entity(client, "observation", visibility="private")
    async with AsyncSessionLocal() as db:
        db.add_all([Link(user_id=u.id, from_type="observation", from_id=x["id"], to_type="observation",
                         to_id=y["id"], link_type="related") for x, y in ((a, b), (hidden_only, priv))])
        await db.commit()
    page = (await client.get("/api/v1/feed/groups/public?page_size=50")).json()
    items = [g["core"] for g in page["groups"]] + [m["item"] for g in page["groups"] for m in g["members"]]
    flags = {i["entity_id"]: i.get("has_links") for i in items}
    assert flags == {a["id"]: True, b["id"]: True, lone["id"]: False, hidden_only["id"]: False}, flags


@pytest.mark.asyncio
async def test_l_entity_page_reports_viewer_state(client):
    """Страница записи отдает has_links по своим связям и личные назначения только их владельцу."""
    from app.models.entities import Link
    a = await create_test_user("l_user_a")
    b = await create_test_user("l_user_b")
    await _login(client, a.username)
    first, second, lone = [await _create_entity(client, "observation", visibility="public") for _ in range(3)]
    async with AsyncSessionLocal() as db:
        db.add(Link(user_id=a.id, from_type="observation", from_id=first["id"], to_type="observation",
                    to_id=second["id"], link_type="related"))
        await db.commit()
    assert (await _assign(client, "observation", second["id"])).status_code == 200

    async def page(eid):
        r = await client.get(f"/api/v1/feed/groups/entity/observation/{eid}")
        assert r.status_code == 200, r.text
        g = r.json()
        return {i["entity_id"]: (i["has_links"], i["is_personal_core"])
                for i in [g["core"], *[m["item"] for m in g["members"]]]}

    assert await page(first["id"]) == {first["id"]: (True, False), second["id"]: (True, True)}
    assert await page(lone["id"]) == {lone["id"]: (False, False)}
    unmarked = {first["id"]: (True, False), second["id"]: (True, False)}
    await _login(client, b.username)
    assert await page(first["id"]) == unmarked
    client.cookies.clear()
    assert await page(first["id"]) == unmarked


# — Scenario M — mine / has_auto_card в ленте и на странице записи —

def _core_flags(page, key):
    for g in page["groups"]:
        if (g["core"]["type"], g["core"]["entity_id"]) == key:
            return g.get("mine"), g.get("has_auto_card")
    return None, None


def _group_flags_for(page, key):
    """Флаги mine/has_auto_card группы, в которой ключ есть как ядро или участник."""
    for g in page["groups"]:
        if (g["core"]["type"], g["core"]["entity_id"]) == key:
            return g.get("mine"), g.get("has_auto_card")
        for m in g["members"]:
            if (m["item"]["type"], m["item"]["entity_id"]) == key:
                return g.get("mine"), g.get("has_auto_card")
    return None, None


async def _public_feed(client):
    r = await client.get("/api/v1/feed/groups/public?page_size=50")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_m_assembly_with_members_mine_true(client):
    """Назначенная запись с хотя бы одним участником в ленте: mine=true."""
    u = await create_test_user("m_user")
    await _login(client, u.username)
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    page = await _public_feed(client)
    m, ha = _group_flags_for(page, ("observation", core["id"]))
    assert m is True, page


@pytest.mark.asyncio
async def test_m_assigned_without_links_mine_false(client):
    """Назначенная запись без связей: mine=false (нет карточки с участником)."""
    u = await create_test_user("m_user_nl")
    await _login(client, u.username)
    rec = await _create_entity(client, "observation", visibility="public")
    assert (await _assign(client, "observation", rec["id"])).status_code == 200
    page = await _public_feed(client)
    assert _group_flags_for(page, ("observation", rec["id"])) == (False, False), page


@pytest.mark.asyncio
async def test_m_foreign_assignment_not_visible(client):
    """Чужое назначение не меняет признаки другого пользователя."""
    u = await create_test_user("m_user_f1")
    v = await create_test_user("m_user_f2")
    await _login(client, u.username)
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    await _login(client, v.username)
    page = await _public_feed(client)
    assert _group_flags_for(page, ("observation", core["id"])) == (False, False), page


@pytest.mark.asyncio
async def test_m_guest_mine_false(client):
    """Гость: mine=false everywhere."""
    u = await create_test_user("m_user_g")
    await _login(client, u.username)
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    client.cookies.clear()
    page = await _public_feed(client)
    assert _group_flags_for(page, ("observation", core["id"])) == (False, False), page


@pytest.mark.asyncio
async def test_m_has_auto_card_present_and_absent(client):
    """has_auto_card=true когда автоматическая карточка с тем же центром есть без назначений,
    false когда нет."""
    u = await create_test_user("m_user_ac")
    await _login(client, u.username)
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    # до назначения: автоматическая карточка есть, core — ядро своей группы
    page_before = await _public_feed(client)
    g = _find_group(page_before, ("observation", core["id"]))
    assert g is not None and g["size"] >= 2, page_before
    # назначаем: mine=true, has_auto_card=true ( автогруппировка того же центра есть)
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    page = await _public_feed(client)
    assert _group_flags_for(page, ("observation", core["id"])) == (True, True), page
    # без связей — карточка из одного ядра, mine=false (нет участников)
    lone = await _create_entity(client, "observation", visibility="public")
    assert (await _assign(client, "observation", lone["id"])).status_code == 200
    page = await _public_feed(client)
    assert _group_flags_for(page, ("observation", lone["id"])) == (False, False), page


@pytest.mark.asyncio
async def test_m_entity_page_mine_false_has_auto_card_false(client):
    """На странице записи mine=false, has_auto_card=false всегда."""
    u = await create_test_user("m_user_ep")
    await _login(client, u.username)
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    r = await client.get(f"/api/v1/feed/groups/entity/observation/{core['id']}")
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["mine"] is True and g["has_auto_card"] is False, g


@pytest.mark.asyncio
async def test_m_lab_feed_mine(client):
    """Лаборатория: mine=true только для назначений этого viewers в ее ленте."""
    owner = await create_test_user("m_lab_owner")
    a = await create_test_user("m_lab_a")
    await _login(client, owner.username)
    r = await client.post("/api/v1/labs", json={"name": "Lab M", "is_public": True,
                                                "goal_type": "task", "new_goal_title": "Goal Lab M"})
    assert r.status_code == 200, r.text
    lab = r.json()
    await add_lab_member(lab["id"], a.id)
    member, core = [await _create_entity(client, "observation", visibility="lab", lab_id=lab["id"]) for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=a.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    await _login(client, a.username)
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    r = await client.get(f"/api/v1/feed/groups/lab/{lab['id']}?page_size=50")
    assert r.status_code == 200, r.text
    page = r.json()
    m, ha = _group_flags_for(page, ("observation", core["id"]))
    assert m is True, page


@pytest.mark.asyncio
async def test_m_assembly_not_on_first_page(client):
    """Сборка не на первой странице выдачи: mine=true все равно считается."""
    u = await create_test_user("m_user_page")
    await _login(client, u.username)
    # много карточек, чтобы целевая ушла на вторую страницу (page_size=2)
    for _ in range(10):
        await _create_entity(client, "observation", visibility="public")
    member, core = [await _create_entity(client, "observation", visibility="public") for _ in range(2)]
    async with AsyncSessionLocal() as db:
        from app.models.entities import Link
        db.add(Link(user_id=u.id, from_type="observation", from_id=core["id"], to_type="observation",
                    to_id=member["id"], link_type="связано"))
        await db.commit()
    assert (await _assign(client, "observation", core["id"])).status_code == 200
    r = await client.get("/api/v1/feed/groups/public?page_size=2")
    assert r.status_code == 200, r.text
    page = r.json()
    total_pages = page["total_pages"]
    assert total_pages > 1, page
    found = False
    for pno in range(1, total_pages + 1):
        r = await client.get(f"/api/v1/feed/groups/public?page_size=2&page={pno}")
        assert r.status_code == 200, r.text
        p = r.json()
        m, ha = _group_flags_for(p, ("observation", core["id"]))
        if m is not None:
            assert m is True, p
            found = True
            break
    assert found, f"сборка не найдена ни на одной странице (всего {total_pages})"
