"""Merging the updates of the original into a branch: who may decide, what each decision does, and that an accepted
text points at the copies of the branch."""
import uuid

import pytest
from sqlalchemy import func, select, update

from app.api.v1 import fork_merge_api
from app.db.session import AsyncSessionLocal
from app.main import app
from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.models.entities import Hypothesis, Observation, Prediction
from app.models.fork import Fork, ForkItem
from app.services import fork_updates
from app.services.fork_graph import build_manifest
from app.services.fork_copy import Link
from app.services.fork_runner import run_fork
from app.services.fork_updates import fork_changes
from tests.test_fork_api import _login
from tests.test_fork_copy import _make
from tests.test_fork_lab import _lab, _rec, _start
from tests.test_fork_runner import _mk_user
from tests.test_fork_updates import _setup


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setattr(fork_updates, "CACHE_SECONDS", 0)


async def _as(client, username):
    client.cookies.clear()
    await _login(client, username)


def _url(fid, tail=""):
    return f"/api/v1/forks/{fid}/updates{tail}"


def _node(hid):
    return {"type": "hypothesis", "id": hid}


async def _copy_item(db, fid, source_id):
    return (await db.execute(select(ForkItem).where(
        ForkItem.fork_id == fid, ForkItem.source_type == "hypothesis", ForkItem.source_id == source_id))).scalar_one()


@pytest.mark.asyncio
async def test_the_view_shows_both_versions_of_what_changed(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g1")
        old = hyp.name
        hyp.name = "A sharper wording"
        await db.commit()
    await _as(client, "fu-mg1")
    r = await client.get(_url(fid))
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["changed"]) == 1 and j["added"] == []
    fields = {f["field"]: f for f in j["changed"][0]["fields"]}
    assert fields["name"]["mine"] == old and fields["name"]["theirs"] == "A sharper wording"


@pytest.mark.asyncio
async def test_accept_replaces_the_text_keeps_the_state_and_reruns_the_postprocessing(client, monkeypatch):
    calls = []

    async def fake(user_id, etype, eid, text):
        calls.append((user_id, etype, eid, text))

    monkeypatch.setattr(fork_merge_api, "run_entity_postprocessing_background", fake)
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g2")
        hid, me_id = hyp.id, me.id
        cid = (await _copy_item(db, fid, hid)).entity_id
        copy = await db.get(Hypothesis, cid)
        before = (copy.status, copy.visibility, copy.lab_id, copy.maturity)
        hyp.name = "Accepted wording"
        await db.commit()
    await _as(client, "fu-mg2")
    r = await client.post(_url(fid, "/accept"), json=_node(hid))
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        copy = await db.get(Hypothesis, cid)
        assert copy.name == "Accepted wording"
        assert (copy.status, copy.visibility, copy.lab_id, copy.maturity) == before
        assert await fork_changes(db, me_id) == []
        assert calls == [(me_id, "hypothesis", cid, f"Accepted wording. {copy.description}")]
    h = await client.get(app.url_path_for("entity_history", entity_type="hypothesis", entity_id=cid))
    assert h.status_code == 200 and len(h.json()) >= 1  # the edit is in the history, so the usual undo can revert it


@pytest.mark.asyncio
async def test_links_in_an_accepted_text_lead_to_the_copies_of_the_branch(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fu-ah3")
        me = await _mk_user(db, "fu-mh3")
        lab = await _lab(db, author, public=True)
        h1 = await _rec(db, Hypothesis, lab, author)
        h2 = await _rec(db, Hypothesis, lab, author)
        h1.visibility = h2.visibility = "public"
        h1.description = f'<p>see <a href="meridian://hypothesis/{h2.id}">other</a></p>'
        await db.commit()
        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
        c1 = (await _copy_item(db, fid, h1.id)).entity_id
        c2 = (await _copy_item(db, fid, h2.id)).entity_id
        h1id, h2id = h1.id, h2.id
        assert c2 != h2id
        h1.description = f'<p>new text <a href="meridian://hypothesis/{h2id}">other</a></p>'
        await db.commit()
    await _as(client, "fu-mh3")
    r = await client.post(_url(fid, "/accept"), json=_node(h1id))
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        text = (await db.get(Hypothesis, c1)).description
        assert "new text" in text
        assert f'meridian://hypothesis/{c2}"' in text and f'meridian://hypothesis/{h2id}"' not in text


@pytest.mark.asyncio
async def test_keep_leaves_the_copy_and_stops_reminding_about_that_version(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g4")
        hid, me_id, old = hyp.id, me.id, hyp.name
        cid = (await _copy_item(db, fid, hid)).entity_id
        hyp.name = "Not for me"
        await db.commit()
    await _as(client, "fu-mg4")
    assert (await client.post(_url(fid, "/keep"), json=_node(hid))).status_code == 200
    async with AsyncSessionLocal() as db:
        assert (await db.get(Hypothesis, cid)).name == old
        assert await fork_changes(db, me_id) == []
        hyp = await db.get(Hypothesis, hid)
        hyp.name = "Edited once more"
        await db.commit()
        assert len(await fork_changes(db, me_id)) == 1  # a new edit is a new reason to ask


@pytest.mark.asyncio
async def test_add_copies_a_new_record_into_the_branch_lab_with_its_links(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g5")
        hid, me_id = hyp.id, me.id
        c1 = (await _copy_item(db, fid, hid)).entity_id
        lab_of_copy = (await db.get(Hypothesis, c1)).lab_id
        h2 = await _rec(db, Hypothesis, lab, author)
        h2.visibility = "public"
        await db.commit()
        h2id = h2.id
        await _make(db, Link, user_id=author.id, from_type="hypothesis", from_id=hid, to_type="hypothesis", to_id=h2id)
        await db.commit()
    await _as(client, "fu-mg5")
    j = (await client.get(_url(fid))).json()
    assert [(a["type"], a["id"]) for a in j["added"]] == [("hypothesis", h2id)]
    r = await client.post(_url(fid, "/add"), json=_node(h2id))
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        c2 = (await _copy_item(db, fid, h2id)).entity_id
        copy2 = await db.get(Hypothesis, c2)
        assert copy2.user_id == me_id and copy2.lab_id == lab_of_copy and c2 == r.json()["copy_id"]
        linked = (await db.execute(select(Link).where(
            Link.user_id == me_id, Link.from_type == "hypothesis", Link.from_id == c1, Link.to_id == c2))).scalars().all()
        assert len(linked) == 1
        assert await fork_changes(db, me_id) == []


@pytest.mark.asyncio
async def test_dismiss_hides_a_new_record_and_may_be_repeated(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g6")
        me_id = me.id
        h2 = await _rec(db, Hypothesis, lab, author)
        h2.visibility = "public"
        await db.commit()
        h2id = h2.id
    await _as(client, "fu-mg6")
    assert (await client.post(_url(fid, "/dismiss"), json=_node(h2id))).status_code == 200
    assert (await client.post(_url(fid, "/dismiss"), json=_node(h2id))).status_code == 200
    async with AsyncSessionLocal() as db:
        assert await fork_changes(db, me_id) == []


@pytest.mark.asyncio
async def test_only_the_owner_of_the_branch_may_look_or_decide(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g7")
        hid = hyp.id
        h2 = await _rec(db, Hypothesis, lab, author)
        h2.visibility = "public"
        hyp.name = "Edited"
        await db.commit()
        h2id = h2.id
    await _as(client, "fu-ag7")  # the author of the original is a stranger to this branch
    assert (await client.get(_url(fid))).status_code == 404
    for tail, hid_ in (("/accept", hid), ("/keep", hid), ("/add", h2id), ("/dismiss", h2id)):
        r = await client.post(_url(fid, tail), json=_node(hid_))
        assert r.status_code == 404, (tail, r.status_code)
    async with AsyncSessionLocal() as db:
        assert (await _copy_item(db, fid, hid)) is not None  # nothing was added or changed behind the owner's back
        assert (await db.execute(select(ForkItem).where(ForkItem.fork_id == fid, ForkItem.source_id == h2id))).first() is None


@pytest.mark.asyncio
async def test_an_original_that_became_private_cannot_be_accepted_and_unknown_types_are_refused(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "g8")
        hid = hyp.id
        cid = (await _copy_item(db, fid, hid)).entity_id
        old = (await db.get(Hypothesis, cid)).name
        hyp.name = "Edited then hidden"
        hyp.visibility = "private"
        await db.commit()
    await _as(client, "fu-mg8")
    assert (await client.post(_url(fid, "/accept"), json=_node(hid))).status_code == 404
    assert (await client.post(_url(fid, "/accept"), json={"type": "lab", "id": 1})).status_code == 404
    async with AsyncSessionLocal() as db:
        assert (await db.get(Hypothesis, cid)).name == old


@pytest.mark.asyncio
async def test_a_closed_prediction_cannot_be_accepted_only_kept(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fu-ai9")
        me = await _mk_user(db, "fu-mi9")
        lab = await _lab(db, author, public=True)
        pred = await _rec(db, Prediction, lab, author)
        pred.visibility = "public"
        await db.commit()
        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
        item = (await db.execute(select(ForkItem).where(
            ForkItem.fork_id == fid, ForkItem.entity_type == "prediction"))).scalar_one()
        cid, me_id, pid = item.entity_id, me.id, pred.id
        copy = await db.get(Prediction, cid)
        old = copy.text
        copy.status = CLOSED_PREDICTION_STATUSES[0]  # the copy has a known outcome: it is frozen
        pred.text = "Edited after the copy was closed"
        await db.commit()
    await _as(client, "fu-mi9")
    view = (await client.get(_url(fid))).json()
    assert [c["closed"] for c in view["changed"]] == [True]
    node = {"type": "prediction", "id": pid}
    r = await client.post(_url(fid, "/accept"), json=node)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "closed", r.text
    async with AsyncSessionLocal() as db:
        assert (await db.get(Prediction, cid)).text == old  # nothing was overwritten
        assert len(await fork_changes(db, me_id)) == 1  # and the question is still open
    assert (await client.post(_url(fid, "/keep"), json=node)).status_code == 200
    async with AsyncSessionLocal() as db:
        assert await fork_changes(db, me_id) == []


@pytest.mark.asyncio
async def test_a_branch_of_a_single_record_sees_and_adds_a_newly_linked_record(client):
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fu-ak7")
        me = await _mk_user(db, "fu-mk7")
        lab = await _lab(db, author, public=True)
        hyp = await _rec(db, Hypothesis, lab, author)
        hyp.visibility = "public"
        await db.commit()
        hid, me_id = hyp.id, me.id
        manifest = await build_manifest(db, me, ("hypothesis", hid))
        fork = Fork(user_id=me.id, idempotency_token=uuid.uuid4().hex, source_type="hypothesis", source_id=hid,
                    manifest=manifest, total_items=len(manifest["items"]))
        db.add(fork)
        await db.commit()
        await db.refresh(fork)
        fid = fork.id
        assert await run_fork(db, fid) == "ready"
        assert await fork_changes(db, me_id) == []
        obs = await _rec(db, Observation, lab, author)
        obs.visibility = "public"
        await db.commit()
        oid = obs.id
        await _make(db, Link, user_id=author.id, from_type="hypothesis", from_id=hid, to_type="observation", to_id=oid)
        await db.commit()
    await _as(client, "fu-mk7")
    view = (await client.get(_url(fid))).json()
    assert [(a["type"], a["id"]) for a in view["added"]] == [("observation", oid)]
    r = await client.post(_url(fid, "/add"), json={"type": "observation", "id": oid})
    assert r.status_code == 200, r.text
    async with AsyncSessionLocal() as db:
        copy = await db.get(Observation, r.json()["copy_id"])
        assert copy.user_id == me_id and copy.visibility == "private" and copy.lab_id is None  # a record branch stays private
        hcopy = (await _copy_item(db, fid, hid)).entity_id
        linked = (await db.execute(select(Link).where(
            Link.user_id == me_id, Link.from_type == "hypothesis", Link.from_id == hcopy,
            Link.to_type == "observation", Link.to_id == copy.id))).scalars().all()
        assert len(linked) == 1
        assert await fork_changes(db, me_id) == []


async def _linked_fork(db, tag):
    """Ветка от гипотезы со связанной второй гипотезой: у ветки две живые копии."""
    author = await _mk_user(db, f"fu-a{tag}")
    me = await _mk_user(db, f"fu-m{tag}")
    lab = await _lab(db, author, public=True)
    hyp = await _rec(db, Hypothesis, lab, author)
    other = await _rec(db, Hypothesis, lab, author)
    hyp.visibility = other.visibility = "public"
    await db.commit()
    await _make(db, Link, user_id=author.id, from_type="hypothesis", from_id=hyp.id, to_type="hypothesis", to_id=other.id)
    await db.commit()
    manifest = await build_manifest(db, me, ("hypothesis", hyp.id))
    fork = Fork(user_id=me.id, idempotency_token=uuid.uuid4().hex, source_type="hypothesis", source_id=hyp.id,
                manifest=manifest, total_items=len(manifest["items"]))
    db.add(fork)
    await db.commit()
    await db.refresh(fork)
    assert await run_fork(db, fork.id) == "ready"
    return author, me, hyp, other, fork.id


@pytest.mark.asyncio
async def test_a_branch_whose_root_copy_is_in_the_trash_stays_silent_until_restored(client):
    async with AsyncSessionLocal() as db:
        author, me, hyp, other, fid = await _linked_fork(db, "t2")
        me_id, hid, oid = me.id, hyp.id, other.id
        fork = await db.get(Fork, fid)
        root_id = (await _copy_item(db, fid, hid)).entity_id
        assert (fork.root_type, fork.root_id) == ("hypothesis", root_id)
        await _copy_item(db, fid, oid)  # the second copy is alive and will stay alive
        other.name = "The original of the second copy was edited"
        await db.commit()
        assert len(await fork_changes(db, me_id)) == 1
        await db.execute(update(Hypothesis).where(Hypothesis.id == root_id).values(deleted_at=func.now()))
        await db.commit()
        assert await fork_changes(db, me_id) == []  # the root is in the trash: the whole branch is silent
        await db.execute(update(Hypothesis).where(Hypothesis.id == root_id).values(deleted_at=None))
        await db.commit()
        assert len(await fork_changes(db, me_id)) == 1


@pytest.mark.asyncio
async def test_a_copy_in_the_trash_is_not_counted_or_offered_and_comes_back_with_it(client):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "t1")
        hid, me_id = hyp.id, me.id
        cid = (await _copy_item(db, fid, hid)).entity_id
        hyp.name = "Edited while the copy is in the trash"
        await db.commit()
        assert len(await fork_changes(db, me_id)) == 1
        await db.execute(update(Hypothesis).where(Hypothesis.id == cid).values(deleted_at=func.now()))
        await db.commit()
        assert await fork_changes(db, me_id) == []  # the bell and the page must agree: nothing to decide
    await _as(client, "fu-mt1")
    assert (await client.get(_url(fid))).json()["changed"] == []
    async with AsyncSessionLocal() as db:
        await db.execute(update(Hypothesis).where(Hypothesis.id == cid).values(deleted_at=None))
        await db.commit()
        assert len(await fork_changes(db, me_id)) == 1

