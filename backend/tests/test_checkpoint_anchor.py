"""External anchor of snapshots: batches, retries, confirmation, and what survives the deletion of a lab."""
import base64
from datetime import datetime

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db.session import AsyncSessionLocal
from app.models.checkpoints import CheckpointAnchor, CheckpointAnchorLeaf, LabCheckpoint
from app.services import anchor_merkle as mk
from app.services import anchor_ots
from app.services import checkpoint_anchor as svc
from tests.test_lab_checkpoints import _snapshot, _world
from tests.test_undo import _login


class Calendars:
    """Stands in for the network: remembers what was submitted, can be switched off, decides when a block exists."""

    def __init__(self):
        self.submitted, self.upgraded, self.down, self.height = [], [], False, None

    def submit(self, digest, calendars=None):
        if self.down:
            raise anchor_ots.AnchorUnavailable("down")
        self.submitted.append(digest)
        return b"proof:" + digest.hex().encode()

    def upgrade(self, proof):
        self.upgraded.append(proof)
        return (b"done:" + proof, self.height) if self.height is not None else (proof, None)


@pytest.fixture
def net(monkeypatch):
    c = Calendars()
    monkeypatch.setattr(anchor_ots, "submit", c.submit)
    monkeypatch.setattr(anchor_ots, "upgrade", c.upgrade)
    return c


async def _snap(client, name):
    w = await _world(name)
    await _login(client, name)
    cp = await _snapshot(client, w.lab_id, "t")
    return w, cp["id"]


async def _leaves(anchor_id):
    async with AsyncSessionLocal() as db:
        return (await db.execute(
            select(CheckpointAnchorLeaf).where(CheckpointAnchorLeaf.anchor_id == anchor_id).order_by(CheckpointAnchorLeaf.position)
        )).scalars().all()


async def _hash(cid):
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(LabCheckpoint.commit_hash).where(LabCheckpoint.id == cid))).scalar_one()


async def _anchor(anchor_id):
    async with AsyncSessionLocal() as db:
        return await db.get(CheckpointAnchor, anchor_id)


@pytest.mark.asyncio
async def test_a_round_anchors_every_new_snapshot_once_and_each_leaf_proves_its_place(client, net):
    _, a = await _snap(client, "an-a")
    _, b = await _snap(client, "an-b")
    anchor_id = await svc.run_anchor_round()
    assert anchor_id is not None and len(net.submitted) == 1
    leaves = await _leaves(anchor_id)
    by_cp = {leaf.checkpoint_id: leaf for leaf in leaves}
    assert {a, b} <= set(by_cp)
    assert by_cp[a].commit_hash == await _hash(a) and by_cp[b].commit_hash == await _hash(b)
    data = [mk.leaf_data(leaf.commit_hash) for leaf in leaves]
    root = mk.root(data)
    assert root == net.submitted[0]
    anchor = await _anchor(anchor_id)
    assert anchor.root_hash == root.hex() and anchor.leaf_count == len(leaves) and anchor.btc_height is None
    assert anchor.proof == b"proof:" + root.hex().encode()
    for leaf in leaves:
        assert mk.verify(mk.leaf_data(leaf.commit_hash), mk.path(data, leaf.position), root)
    assert await svc.run_anchor_round() is None and len(net.submitted) == 1  # nothing new, nothing sent


@pytest.mark.asyncio
async def test_with_every_calendar_down_nothing_is_saved_and_the_next_round_picks_the_snapshot_up(client, net):
    _, a = await _snap(client, "an-d")
    async with AsyncSessionLocal() as db:
        before = (await db.execute(select(func.count()).select_from(CheckpointAnchor))).scalar_one()
    net.down = True
    assert await svc.run_anchor_round() is None
    async with AsyncSessionLocal() as db:
        assert (await db.execute(select(func.count()).select_from(CheckpointAnchor))).scalar_one() == before
        assert (await db.execute(select(func.count()).select_from(CheckpointAnchorLeaf).where(CheckpointAnchorLeaf.checkpoint_id == a))).scalar_one() == 0
    net.down = False
    anchor_id = await svc.run_anchor_round()
    assert a in {leaf.checkpoint_id for leaf in await _leaves(anchor_id)}


@pytest.mark.asyncio
async def test_upgrade_waits_for_the_block_then_stores_the_finished_proof_and_stops_asking(client, net):
    await _snap(client, "an-u")
    anchor_id = await svc.run_anchor_round()
    await svc.run_anchor_upgrade()  # the digest is not in a block yet
    anchor = await _anchor(anchor_id)
    assert anchor.btc_height is None and anchor.confirmed_at is None and not anchor.proof.startswith(b"done:")
    net.height = 900_001
    assert await svc.run_anchor_upgrade() >= 1
    anchor = await _anchor(anchor_id)
    assert anchor.btc_height == 900_001 and anchor.confirmed_at is not None and anchor.proof.startswith(b"done:")
    asked = len(net.upgraded)
    await svc.run_anchor_upgrade()
    assert len(net.upgraded) == asked  # a confirmed proof is not asked about again


@pytest.mark.asyncio
async def test_deleting_a_lab_keeps_the_tree_recomputable_and_the_other_proofs_valid(client, net):
    wa, a = await _snap(client, "an-la")
    _, b = await _snap(client, "an-lb")
    a_hash = await _hash(a)
    anchor_id = await svc.run_anchor_round()
    root = net.submitted[0]
    async with AsyncSessionLocal() as db:
        await db.execute(text("DELETE FROM labs WHERE id = :i"), {"i": wa.lab_id})
        await db.commit()
    leaves = await _leaves(anchor_id)
    assert a_hash in {leaf.commit_hash for leaf in leaves if leaf.checkpoint_id is None}  # the link is gone, the hash stays
    data = [mk.leaf_data(leaf.commit_hash) for leaf in leaves]
    assert mk.root(data) == root  # the anchored root is still reproducible
    mine = next(leaf for leaf in leaves if leaf.checkpoint_id == b)
    assert mk.verify(mk.leaf_data(mine.commit_hash), mk.path(data, mine.position), root)


@pytest.mark.asyncio
async def test_a_snapshot_cannot_sit_in_two_anchors(client, net):
    _, a = await _snap(client, "an-t")
    await svc.run_anchor_round()
    async with AsyncSessionLocal() as db:
        other = CheckpointAnchor(root_hash="0" * 64, leaf_count=1, proof=b"x")
        db.add(other)
        await db.flush()
        db.add(CheckpointAnchorLeaf(anchor_id=other.id, position=0, checkpoint_id=a, commit_hash="0" * 64))
        with pytest.raises(IntegrityError):
            await db.commit()


async def _list(client, lab_id):
    r = await client.get(f"/api/v1/labs/{lab_id}/checkpoints")
    assert r.status_code == 200, r.text
    return {c["id"]: c for c in r.json()}


@pytest.mark.asyncio
async def test_list_shows_the_anchor_state_through_its_whole_life(client, net):
    w, cid = await _snap(client, "an-st")
    assert (await _list(client, w.lab_id))[cid]["anchor"] == {"state": "none", "at": None, "btc_height": None}
    assert await svc.run_anchor_round() is not None
    pending = (await _list(client, w.lab_id))[cid]["anchor"]
    assert set(pending) == {"state", "at", "btc_height"}  # весь набор ключей, а не только нужные поля
    assert pending["state"] == "pending" and pending["at"] and pending["btc_height"] is None
    net.height = 850000
    assert await svc.run_anchor_upgrade() >= 1
    done = (await _list(client, w.lab_id))[cid]["anchor"]
    assert set(done) == {"state", "at", "btc_height"}
    assert done["state"] == "confirmed" and done["btc_height"] == 850000
    assert datetime.fromisoformat(done["at"]) > datetime.fromisoformat(pending["at"])  # дата подтверждения, а не отправки


@pytest.mark.asyncio
async def test_public_list_carries_the_anchor_without_people(client, net):
    w, cid = await _snap(client, "an-pub")
    assert await svc.run_anchor_round() is not None
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE labs SET is_public = true WHERE id = :i"), {"i": w.lab_id})
        await db.execute(text("UPDATE lab_checkpoints SET is_published = true, published_at = now() WHERE id = :i"), {"i": cid})
        await db.commit()
    client.cookies.clear()
    client.headers.pop("Authorization", None)
    got = (await _list(client, w.lab_id))[cid]
    assert "created_by" not in got  # это публичный ответ, а не ответ участнику
    assert set(got["anchor"]) == {"state", "at", "btc_height"}  # ни людей, ни лишних полей
    assert got["anchor"]["state"] == "pending"


async def _proof(client, lab_id, cid, **params):
    return await client.get(f"/api/v1/labs/{lab_id}/checkpoints/{cid}/anchor", params=params)


@pytest.mark.asyncio
async def test_proof_is_a_valid_inclusion_proof_and_the_ots_file_is_the_stored_one(client, net):
    w, a = await _snap(client, "an-pr")
    b = (await _snapshot(client, w.lab_id, "t2"))["id"]
    assert await svc.run_anchor_round() is not None
    proofs = {}
    for cid in (a, b):
        r = await _proof(client, w.lab_id, cid)
        assert r.status_code == 200, r.text
        assert "attachment" in r.headers["content-disposition"]
        p = r.json()
        assert p["format"] == "meridian.anchor-proof.v1" and p["commit_hash"] == await _hash(cid)
        assert p["leaf_data"] == mk.leaf_data(p["commit_hash"]).hex()
        path = [(s["side"], bytes.fromhex(s["hash"])) for s in p["merkle_path"]]
        assert mk.verify(bytes.fromhex(p["leaf_data"]), path, bytes.fromhex(p["root"]))
        assert p["state"] == "pending" and p["btc_height"] is None
        assert base64.b64decode(p["ots"]) == b"proof:" + p["root"].encode()  # the stored stamp, byte for byte
        proofs[cid] = p
    assert proofs[a]["root"] == proofs[b]["root"] and proofs[a]["merkle_path"] != proofs[b]["merkle_path"]
    raw = await _proof(client, w.lab_id, a, format="ots")
    assert raw.status_code == 200 and raw.content == base64.b64decode(proofs[a]["ots"])
    assert raw.headers["content-type"].startswith("application/octet-stream") and ".ots" in raw.headers["content-disposition"]
    net.height = 900_002
    assert await svc.run_anchor_upgrade() >= 1
    done = (await _proof(client, w.lab_id, a)).json()
    assert done["state"] == "confirmed" and done["btc_height"] == 900_002
    assert base64.b64decode(done["ots"]).startswith(b"done:")  # the finished stamp, not the pending one


@pytest.mark.asyncio
async def test_proof_does_not_exist_until_the_snapshot_is_anchored(client, net):
    w, cid = await _snap(client, "an-pn")
    r = await _proof(client, w.lab_id, cid)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_anchored"
    assert await svc.run_anchor_round() is not None
    assert (await _proof(client, w.lab_id, cid)).status_code == 200


@pytest.mark.asyncio
async def test_stranger_gets_the_proof_only_for_a_published_snapshot_of_a_public_lab(client, net):
    w, cid = await _snap(client, "an-ps")
    assert await svc.run_anchor_round() is not None
    client.cookies.clear()
    client.headers.pop("Authorization", None)
    assert (await _proof(client, w.lab_id, cid)).status_code == 404  # closed lab
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE labs SET is_public = true WHERE id = :i"), {"i": w.lab_id})
        await db.commit()
    assert (await _proof(client, w.lab_id, cid)).status_code == 404  # public lab, snapshot not published
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE lab_checkpoints SET is_published = true, published_at = now() WHERE id = :i"), {"i": cid})
        await db.commit()
    r = await _proof(client, w.lab_id, cid)
    assert r.status_code == 200 and r.json()["commit_hash"] == await _hash(cid)
