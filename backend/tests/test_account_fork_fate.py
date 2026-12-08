"""What happens to branches when an account is deleted: the copies stay with their owners and lose the author's
name; a laboratory is erased by the one shared function; the deletion screen gets honest numbers."""
import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.entities import Hypothesis, Result
from app.models.fork import ForkItem
from app.models.i18n import ContentTranslation
from app.models.social import Lab
from app.models.user import User
from app.services.fork_runner import run_fork
from tests.test_fork_api import _login
from tests.test_fork_lab import _lab, _rec, _start
from tests.test_fork_lab_results import _new_lab_id, _result
from tests.test_fork_runner import _mk_user

PASSWORD = "pass12345"


async def _delete_me(client):
    r = await client.request("DELETE", "/api/v1/auth/me", json={"password": PASSWORD})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_a_branch_survives_its_original_author_and_loses_only_the_name(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fa-author")
        me = await _mk_user(db, "fa-me")
        lab = await _lab(db, author, public=True)
        await _rec(db, Hypothesis, lab, author)
        await db.commit()
        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
        new_id = await _new_lab_id(db, fid)
        me_id, author_id = me.id, author.id
    await _login(client, "fa-author")
    await _delete_me(client)
    async with AsyncSessionLocal() as db:
        assert await db.get(User, author_id) is None
        assert await db.get(Lab, new_id) is not None
        copies = (await db.execute(select(Hypothesis).where(Hypothesis.lab_id == new_id))).scalars().all()
        assert len(copies) == 1 and copies[0].user_id == me_id
        items = (await db.execute(select(ForkItem).where(ForkItem.fork_id == fid))).scalars().all()
        assert items and all(i.source_author_id is None and i.origin_author_id is None for i in items)
    await _login(client, "fa-me")
    r = await client.get(f"/api/v1/forks/origin/lab/{new_id}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["author"], j["source_author"], j["source"], j["from_own"]) == (None, None, None, False)


@pytest.mark.asyncio
async def test_deleting_an_account_clears_a_forked_lab_with_everything_that_has_no_foreign_key(client):
    async with AsyncSessionLocal() as db:
        owner = await _mk_user(db, "fb-owner")
        me = await _mk_user(db, "fb-me")
        lab = await _lab(db, owner, public=True)
        await _rec(db, Hypothesis, lab, owner)
        await _result(db, lab, owner, "Итог", is_published=True)
        await db.commit()
        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
        new_id = await _new_lab_id(db, fid)
        res_copy = (await db.execute(select(Result).where(Result.lab_id == new_id))).scalar_one()
        db.add(ContentTranslation(entity_type="result", entity_id=res_copy.id, field="title", source_hash="h",
                                  target_lang="en", translated_text="t"))
        await db.commit()
        res_copy_id, orig_id = res_copy.id, lab.id
    await _login(client, "fb-me")
    await _delete_me(client)
    async with AsyncSessionLocal() as db:
        assert await db.get(Lab, new_id) is None
        assert await db.get(Lab, orig_id) is not None  # the original is untouched
        assert (await db.execute(select(Result).where(Result.lab_id == orig_id))).scalars().all()
        left = (await db.execute(select(ContentTranslation).where(
            ContentTranslation.entity_type == "result", ContentTranslation.entity_id == res_copy_id))).scalars().all()
        assert left == []


@pytest.mark.asyncio
async def test_the_deletion_screen_gets_honest_numbers(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        lab = await _lab(db, author, public=True)
        hyp = await _rec(db, Hypothesis, lab, author)
        hyp.visibility = "public"
        await db.commit()
        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
    await _login(client, "fc-author")
    r = await client.get("/api/v1/auth/me/deletion-impact")
    assert r.status_code == 200, r.text
    assert r.json() == {"public_records": 1, "own_labs": 1, "branches_by_others": 1, "archived_comments": 0}
    await _login(client, "fc-me")
    r = await client.get("/api/v1/auth/me/deletion-impact")
    assert r.json() == {"public_records": 0, "own_labs": 1, "branches_by_others": 0, "archived_comments": 0}


@pytest.mark.asyncio
async def test_a_fork_still_copying_when_its_owner_leaves_is_not_run_and_leaves_nothing(client):
    async with AsyncSessionLocal() as db:
        owner = await _mk_user(db, "fd-owner")
        me = await _mk_user(db, "fd-me")
        lab = await _lab(db, owner, public=True)
        await _rec(db, Hypothesis, lab, owner)
        await db.commit()
        fid = (await _start(db, me, lab)).id  # queued, the worker has not taken it yet
        me_id, orig_id = me.id, lab.id
    await _login(client, "fd-me")
    await _delete_me(client)
    async with AsyncSessionLocal() as db:
        assert await run_fork(db, fid) == "missing"  # the row went with the account, the worker does nothing
        assert (await db.execute(select(Lab).where(Lab.owner_id == me_id))).scalars().all() == []
        assert (await db.execute(select(Hypothesis).where(Hypothesis.user_id == me_id))).scalars().all() == []
        assert (await db.execute(select(ForkItem).where(ForkItem.fork_id == fid))).scalars().all() == []
        assert await db.get(Lab, orig_id) is not None  # the original is untouched
