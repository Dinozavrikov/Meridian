"""The notification center: a failing kind does not break the others, lists are capped with an exact count,
and the built-in kinds are registered and quiet for a person with nothing to read."""
import pytest

from app.db.session import AsyncSessionLocal
from app.services.notifications import NotificationItem, collect, collect_counts, kinds, register, unregister
from tests.test_fork_runner import _mk_user


class _Boom:
    kind = "boom"
    email_pref = None

    async def count(self, db, user):
        raise RuntimeError("count failed")

    async def items(self, db, user, limit):
        raise RuntimeError("items failed")


class _Many:
    kind = "many"
    email_pref = None

    async def count(self, db, user):
        return 25

    async def items(self, db, user, limit):
        return [NotificationItem(kind="many", key=str(i), entity_type="hypothesis", entity_id=i, title=f"t{i}")
                for i in range(25)]


def test_built_in_kinds_are_registered():
    assert {"comments", "contradictions"} <= set(kinds())


@pytest.mark.asyncio
async def test_a_person_with_nothing_to_read_gets_an_empty_center():
    async with AsyncSessionLocal() as db:
        user = await _mk_user(db, "nc-empty")
        assert await collect_counts(db, user) == {"total": 0, "kinds": {}}
        assert await collect(db, user) == []


@pytest.mark.asyncio
async def test_a_failing_kind_is_skipped_and_the_rest_still_answer():
    register(_Boom())
    register(_Many())
    try:
        async with AsyncSessionLocal() as db:
            user = await _mk_user(db, "nc-fail")
            counts = await collect_counts(db, user)
            groups = await collect(db, user)
            assert counts == {"total": 25, "kinds": {"many": 25}}
            assert [g["kind"] for g in groups] == ["many"]
            # the session is still usable after the failure
            assert await collect_counts(db, user) == counts
    finally:
        unregister("boom")
        unregister("many")


@pytest.mark.asyncio
async def test_a_long_list_is_capped_but_the_count_stays_exact():
    register(_Many())
    try:
        async with AsyncSessionLocal() as db:
            user = await _mk_user(db, "nc-cap")
            groups = await collect(db, user, limit=20)
            assert groups[0]["count"] == 25 and len(groups[0]["items"]) == 20
            assert groups[0]["items"][0]["key"] == "0" and groups[0]["items"][0]["at"] is None
    finally:
        unregister("many")
