"""The daily letter about updates in the original of a branch: one per person, not repeated for the same state,
silent when switched off, and ready for a new letter once everything has been decided."""
import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.fork import Fork
from app.models.user import NotificationPrefs
from app.services import fork_updates_mail
from app.services.fork_content import content_hash
from tests.test_fork_updates import _item, _setup


@pytest.fixture
def sent(monkeypatch):
    box = []

    async def fake(**kw):
        box.append(kw)

    monkeypatch.setattr(fork_updates_mail, "send_email", fake)
    return box


def _to(box, email):
    return [m for m in box if m["to"] == email]


async def _signature(db, fid):
    return (await db.execute(select(Fork.notified_signature).where(Fork.id == fid))).scalar_one()


@pytest.mark.asyncio
async def test_one_letter_per_state_and_a_new_one_after_a_new_edit(sent):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "m1")
        email = me.email
        await fork_updates_mail.send_fork_update_emails()
        assert _to(sent, email) == []  # nothing changed, nothing to say
        hyp.name = "Edited in the original"
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        got = _to(sent, email)
        assert len(got) == 1 and "Изменено: 1" in got[0]["body"] and "settings/notifications" in got[0]["body"]
        await fork_updates_mail.send_fork_update_emails()
        assert len(_to(sent, email)) == 1  # the same state is not repeated
        hyp.name = "Edited again"
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        assert len(_to(sent, email)) == 2
        assert _to(sent, author.email) == []


@pytest.mark.asyncio
async def test_a_person_who_switched_the_letters_off_gets_none(sent):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "m2")
        db.add(NotificationPrefs(user_id=me.id, fork_updates=False))
        hyp.name = "Edited"
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        assert _to(sent, me.email) == []
        assert await _signature(db, fid) is None


@pytest.mark.asyncio
async def test_once_everything_is_decided_the_signature_is_cleared_for_the_next_edit(sent):
    async with AsyncSessionLocal() as db:
        author, me, lab, hyp, fid = await _setup(db, "m3")
        hyp.name = "Edited"
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        assert len(_to(sent, me.email)) == 1 and await _signature(db, fid) is not None
        (await _item(db, fid)).seen_source_hash = content_hash(hyp)  # the person decided
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        assert len(_to(sent, me.email)) == 1 and await _signature(db, fid) is None
        hyp.name = "Edited a third time"
        await db.commit()
        await fork_updates_mail.send_fork_update_emails()
        assert len(_to(sent, me.email)) == 2
