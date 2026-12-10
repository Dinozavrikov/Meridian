import hashlib

import pytest
from opentimestamps.calendar import CommitmentNotFoundError
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.op import OpAppend, OpSHA256
from opentimestamps.core.timestamp import Timestamp

from app.services import anchor_merkle as mk
from app.services import anchor_ots


def _data(i):
    return mk.leaf_data(hashlib.sha256(str(i).encode()).hexdigest())


@pytest.mark.parametrize("n", list(range(1, 41)))
def test_every_leaf_proves_its_place_and_nothing_else_does(n):
    leaves = [_data(i) for i in range(n)]
    r = mk.root(leaves)
    for i in range(n):
        proof = mk.path(leaves, i)
        assert mk.verify(leaves[i], proof, r)
        assert not mk.verify(_data(1000 + i), proof, r)  # another snapshot does not fit this path
        if proof:
            side, sib = proof[0]
            bent = [(side, bytes([sib[0] ^ 1]) + sib[1:])] + proof[1:]
            assert not mk.verify(leaves[i], bent, r)  # a changed neighbour breaks the path
    assert not mk.verify(leaves[0], mk.path(leaves, 0), bytes(32))


def test_the_root_depends_on_the_order_and_the_content_and_rejects_nonsense():
    a, b, c = _data(1), _data(2), _data(3)
    assert mk.root([a, b, c]) != mk.root([b, a, c]) and mk.root([a, b, c]) != mk.root([a, b])
    assert mk.root([a]) == hashlib.sha256(b"\x00" + a).digest()
    with pytest.raises(ValueError):
        mk.root([])
    with pytest.raises(ValueError):
        mk.leaf_data("abc")
    with pytest.raises(IndexError):
        mk.path([a], 1)


class FakeCalendar:
    down: set = set()
    block: dict = {}  # url -> height, when the calendar has put the digest into a block

    def __init__(self, url, user_agent=None):
        self.url = url

    def submit(self, digest, timeout=None):
        if self.url in FakeCalendar.down:
            raise OSError("down")
        stamp = Timestamp(digest)
        hashed = stamp.ops.add(OpAppend(self.url.encode()[-8:])).ops.add(OpSHA256())
        hashed.attestations.add(PendingAttestation(self.url))
        return stamp

    def get_timestamp(self, commitment, timeout=None):
        height = FakeCalendar.block.get(self.url)
        if height is None:
            raise CommitmentNotFoundError("pending")
        stamp = Timestamp(commitment)
        stamp.attestations.add(BitcoinBlockHeaderAttestation(height))
        return stamp


@pytest.fixture
def cal(monkeypatch):
    FakeCalendar.down, FakeCalendar.block = set(), {}
    monkeypatch.setattr(anchor_ots, "RemoteCalendar", FakeCalendar)
    return FakeCalendar


def _pending_uris(proof):
    return sorted(a.uri for _, a in anchor_ots._load(proof).timestamp.all_attestations() if isinstance(a, PendingAttestation))


def test_submit_merges_every_calendar_into_one_proof_for_that_digest(cal):
    digest = hashlib.sha256(b"root").digest()
    proof = anchor_ots.submit(digest)
    assert _pending_uris(proof) == sorted(anchor_ots.CALENDARS)
    assert anchor_ots._load(proof).timestamp.msg == digest
    assert anchor_ots.bitcoin_height(proof) is None


def test_submit_survives_one_calendar_down_and_fails_when_all_are(cal):
    digest = hashlib.sha256(b"root").digest()
    cal.down = {anchor_ots.CALENDARS[0]}
    assert _pending_uris(anchor_ots.submit(digest)) == sorted(anchor_ots.CALENDARS[1:])
    cal.down = set(anchor_ots.CALENDARS)
    with pytest.raises(anchor_ots.AnchorUnavailable):
        anchor_ots.submit(digest)
    with pytest.raises(ValueError):
        anchor_ots.submit(b"short")


def test_upgrade_stays_pending_until_a_calendar_has_the_block_then_returns_its_height(cal):
    proof = anchor_ots.submit(hashlib.sha256(b"root").digest())
    same, height = anchor_ots.upgrade(proof)
    assert height is None and _pending_uris(same) == sorted(anchor_ots.CALENDARS)
    cal.block = {anchor_ots.CALENDARS[1]: 900_001, anchor_ots.CALENDARS[2]: 900_002}
    done, height = anchor_ots.upgrade(proof)
    assert height == 900_001  # the earliest block wins
    assert anchor_ots.bitcoin_height(done) == 900_001  # and it survives a round trip through bytes
    assert anchor_ots._load(done).timestamp.msg == anchor_ots._load(proof).timestamp.msg


def test_the_leaf_and_root_format_is_pinned_because_outsiders_verify_against_it():
    # These values are computed by hand from RFC 6962; changing them would silently invalidate every published proof.
    one = mk.leaf_data("00" * 32)
    assert one == b"meridian.checkpoint.v1:" + bytes(32)
    assert mk.root([one]).hex() == "71c2aa63197534d5bab51b345bea2075cbb77b1eea72b2e540aa0bc44063f160"
    five = [mk.leaf_data(f"{i:064x}") for i in range(1, 6)]
    assert mk.root(five).hex() == "838d45ee971b8c12de5619163114bc19634913178ae2042128b1c3facd45d14a"
    assert [s for s, _ in mk.path(five, 2)] == ["R", "L", "R"]
