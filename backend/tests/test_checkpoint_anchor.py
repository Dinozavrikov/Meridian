"""External anchor of snapshots: batches, retries, confirmation, and what survives the deletion of a lab."""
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
