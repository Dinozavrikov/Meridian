"""Условия использования: публичное значит CC BY-SA 4.0."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import delete

from app.db.session import AsyncSessionLocal
from app.models.entities import Observation
from app.models.fork import ForkItem, RecordLicense
from app.services.fork_runner import run_fork
from app.services.terms import current_terms
from tests.test_fork_runner import _count, _make, _mk_user, _new_fork, _one, _pub
from tests.test_lab_checkpoints import _dirs, _items, _mk, _snapshot, _world  # noqa: F401
from tests.test_undo import _login

SA = "cc-by-sa-4.0"


async def _terms(db, rec):
    return await current_terms(db, "observation", rec.id)


@pytest.mark.asyncio
async def test_publication_grants_terms_once_and_only_to_public_records():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "tm-a")
        pub = await _pub(db, me)
        priv = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None)
        await db.commit()
        assert (await _terms(db, pub), await _terms(db, priv)) == (SA, None)
        priv.visibility = "public"
        await db.commit()
        assert await _terms(db, priv) == SA
        pub.visibility = "private"
        await db.commit()
        pub.visibility = "public"
        await db.commit()
        assert await _count(db, RecordLicense, RecordLicense.entity_id == pub.id,
                            RecordLicense.entity_type == "observation") == 1


async def _branch(db, user, rec_id):
    fid = (await _new_fork(db, user, ("observation", rec_id))).id
    assert await run_fork(db, fid) == "ready"
    item = await _one(db, ForkItem, ForkItem.fork_id == fid)
    copy = await db.get(Observation, item.entity_id, populate_existing=True)
    return item, copy


@pytest.mark.asyncio
async def test_a_branch_of_a_public_record_carries_the_terms_and_opens_freely():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "tm-author")
        me = await _mk_user(db, "tm-me")
        src = await _pub(db, author)
        await db.commit()
        item, copy = await _branch(db, me, src.id)
        assert item.source_terms == SA and await _terms(db, copy) is None
        again, _ = await _branch(db, me, copy.id)
        assert again.source_terms == SA
        copy.visibility = "public"
        await db.commit()
        assert await _terms(db, copy) == SA


@pytest.mark.asyncio
async def test_backfill_licenses_only_live_public_records_and_is_repeatable():
    versions = Path(__file__).parents[1] / "alembic" / "versions"
    spec = importlib.util.spec_from_file_location("backfill_mod", next(versions.glob("e8a3c1d5f726*.py")))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "tm-fill")
        old = await _pub(db, me)
        gone = await _pub(db, me)
        priv = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None)
        gone.deleted_at = datetime.now(timezone.utc)
        await db.commit()
        ids = [old.id, gone.id, priv.id]
        await db.execute(delete(RecordLicense).where(RecordLicense.entity_type == "observation", RecordLicense.entity_id.in_(ids)))
        await db.commit()
        for _ in range(2):
            await (await db.connection()).run_sync(mod.backfill)
            await db.commit()
        assert [await _terms(db, r) for r in (old, gone, priv)] == [SA, None, None]
        assert await _count(db, RecordLicense, RecordLicense.entity_id == old.id, RecordLicense.entity_type == "observation") == 1


@pytest.mark.asyncio
async def test_snapshot_keeps_the_granted_terms(client):
    w = await _world("tm-owner", public=True)
    async with AsyncSessionLocal() as db:
        rec = await _mk(db, Observation, w.uid["tm-owner"], title="t", text="t", visibility="public", lab_id=w.lab_id)
        await db.commit()
    await _login(client, "tm-owner")
    cp = await _snapshot(client, w.lab_id)
    assert [i.snapshot_data["code"] for i in await _items(cp["id"]) if i.kind == "license"] == [SA]
