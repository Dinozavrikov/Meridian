"""Updates in the original of a branch: what is reported, what stays silent, and that the count agrees with the center."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core.entity_registry import ENTITY_MODELS
from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis
from app.models.fork import ForkDismissedSource, ForkItem
from app.services import fork_updates
from app.services.fork_content import CONTENT_FIELDS, content_hash
from app.services.fork_runner import run_fork
from app.services.fork_updates import fork_changes
from app.services.notifications import collect, collect_counts
from tests.test_fork_lab import _lab, _rec, _start
from tests.test_fork_runner import _mk_user


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setattr(fork_updates, "CACHE_SECONDS", 0)


async def _setup(db, tag):
    author = await _mk_user(db, f"fu-a{tag}")
    me = await _mk_user(db, f"fu-m{tag}")
    lab = await _lab(db, author, public=True)
    hyp = await _rec(db, Hypothesis, lab, author)
    hyp.visibility = "public"
    await db.commit()
    fid = (await _start(db, me, lab)).id
    assert await run_fork(db, fid) == "ready"
    return author, me, lab, hyp, fid


async def _item(db, fid):
    return (await db.execute(select(ForkItem).where(
        ForkItem.fork_id == fid, ForkItem.entity_type == "hypothesis"))).scalar_one()


def test_content_fields_cover_every_record_type_and_are_real_columns():
    assert set(CONTENT_FIELDS) == set(ENTITY_MODELS)
    for etype, fields in CONTENT_FIELDS.items():
        cols = {c.key for c in ENTITY_MODELS[etype].__table__.columns}
        assert set(fields) <= cols, (etype, set(fields) - cols)


@pytest.mark.asyncio
async def test_an_edit_of_the_original_is_reported_and_new_branches_store_the_content_hash():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "1")
        item = await _item(db, fid)
        assert item.source_content_hash == content_hash(hyp)
        assert await fork_changes(db, me.id) == []
        hyp.name = "A sharper wording"
        await db.commit()
        got = await fork_changes(db, me.id)
        assert len(got) == 1 and got[0]["fork_id"] == fid
        assert got[0]["changed"] == [("hypothesis", hyp.id)] and got[0]["added"] == []
        assert await fork_changes(db, author.id) == []  # the author has nothing to be told about


@pytest.mark.asyncio
async def test_columns_that_change_without_the_authors_edit_stay_silent():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "2")
        hyp.evidence_signal = 0.91
        hyp.maturity = 40
        hyp.status = "supported" if hyp.status != "supported" else "open"
        await db.commit()
        assert await fork_changes(db, me.id) == []


@pytest.mark.asyncio
async def test_the_original_that_became_private_is_silent_and_speaks_again_when_public():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "3")
        hyp.name = "Edited while public"
        await db.commit()
        assert len(await fork_changes(db, me.id)) == 1
        hyp.visibility = "private"
        await db.commit()
        assert await fork_changes(db, me.id) == []
        hyp.visibility = "public"
        await db.commit()
        assert len(await fork_changes(db, me.id)) == 1


@pytest.mark.asyncio
async def test_a_version_the_person_already_decided_on_is_not_repeated_until_the_next_edit():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "4")
        hyp.name = "Second wording"
        await db.commit()
        assert len(await fork_changes(db, me.id)) == 1
        (await _item(db, fid)).seen_source_hash = content_hash(hyp)
        await db.commit()
        assert await fork_changes(db, me.id) == []
        hyp.name = "Third wording"
        await db.commit()
        assert len(await fork_changes(db, me.id)) == 1


@pytest.mark.asyncio
async def test_an_old_branch_without_the_content_hash_prefers_noise_to_silence():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "5")
        (await _item(db, fid)).source_content_hash = None
        await db.commit()
        assert await fork_changes(db, me.id) == []  # nothing changed yet
        hyp.evidence_signal = 0.5  # not an edit of the author, but the old full hash sees it
        await db.commit()
        assert len(await fork_changes(db, me.id)) == 1


@pytest.mark.asyncio
async def test_a_new_record_in_the_original_lab_is_added_until_dismissed():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "6")
        hyp2 = await _rec(db, Hypothesis, lab, author)
        hyp2.visibility = "public"
        await db.commit()
        got = await fork_changes(db, me.id)
        assert len(got) == 1 and got[0]["changed"] == [] and got[0]["added"] == [("hypothesis", hyp2.id)]
        db.add(ForkDismissedSource(fork_id=fid, source_type="hypothesis", source_id=hyp2.id))
        await db.commit()
        assert await fork_changes(db, me.id) == []


@pytest.mark.asyncio
async def test_a_deleted_original_is_silent():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "7")
        hyp.name = "Edited, then deleted"
        hyp.deleted_at = datetime.now(timezone.utc)
        await db.commit()
        assert await fork_changes(db, me.id) == []


@pytest.mark.asyncio
async def test_the_center_shows_one_item_per_branch_with_the_exact_count():
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "8")
        hyp.name = "Edited"
        hyp2 = await _rec(db, Hypothesis, lab, author)
        hyp2.visibility = "public"
        await db.commit()
        assert await collect_counts(db, me) == {"total": 2, "kinds": {"fork_updates": 2}}
        groups = await collect(db, me)
        assert [g["kind"] for g in groups] == ["fork_updates"] and groups[0]["count"] == 2
        item = groups[0]["items"][0]
        assert item["payload"] == {"fork_id": fid, "changed": 1, "added": 1} and item["entity_type"] == "lab"


@pytest.mark.asyncio
async def test_the_count_is_cached_and_a_decision_drops_the_cache(monkeypatch):
    import os
    import redis.asyncio as aioredis
    # собственный клиент в цикле событий этого теста: общий клиент приложения создан при импорте, в другом цикле
    client = aioredis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    try:
        await client.ping()
    except Exception as e:
        pytest.skip(f"redis is not reachable from the test container: {e!r}")
    monkeypatch.setattr(fork_updates, "redis_client", client)
    monkeypatch.setattr(fork_updates, "CACHE_SECONDS", 300)
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "9")
        await fork_updates.drop_cache(me.id)
        try:
            hyp.name = "Edited once"
            await db.commit()
            assert await fork_updates.count_for(db, me.id) == 1
            hyp2 = await _rec(db, Hypothesis, lab, author)
            hyp2.visibility = "public"
            await db.commit()
            assert await fork_updates.count_for(db, me.id) == 1  # still the cached number
            await fork_updates.drop_cache(me.id)
            assert await fork_updates.count_for(db, me.id) == 2
        finally:
            await fork_updates.drop_cache(me.id)
            await client.aclose()
