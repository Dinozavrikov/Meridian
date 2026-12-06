from datetime import timezone
from datetime import datetime, timedelta
import pytest
from sqlalchemy import select, func
from app.db.session import AsyncSessionLocal
from app.models.entities import Prediction, PredictionCalibrationResidue as Residue
from app.models.social import Lab
from app.services.calibration_source import (
    calibration_rows, rows_for_lab_by_user, calibration_status_counts, deleted_unverified_count,
)
from app.services.soft_delete import purge_entity
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.models.fork import FORK_STATES, Fork, ForkItem


async def _mk_user(db, username="fork-u"):
    from app.models.user import User
    from app.core.security import hash_password
    user = User(
        username=username, email=f"{username}@example.com",
        password_hash=hash_password("pass12345"), display_name=username,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


import datetime as dt
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy import select

from app.models.entities import (
    EntityEmbedding, EntityStage, EntityTag, Hypothesis, Link, Observation, Prediction,
    ResearchTask, SourceDocument, Tag, TaskScale, TaskScaleHypothesis,
)
from app.models.fork import Fork, ForkItem
from app.models.personal_core_assignment import PersonalCoreAssignment
from app.models.i18n import ContentTranslation
from app.models.social import EntityComment, UserCommentSeen
from app.services.fork_copy import ForkSourceDenied, copy_records


def _fill(col):
    t = col.type
    if isinstance(t, sa.DateTime):
        return dt.datetime.now(dt.timezone.utc) if t.timezone else dt.datetime.now()
    if isinstance(t, sa.Date):
        return dt.date.today()
    if isinstance(t, sa.Boolean):
        return False
    if isinstance(t, sa.Integer):
        return 1
    if isinstance(t, (sa.Float, sa.Numeric)):
        return 0.5
    if isinstance(t, sa.JSON):
        return {}
    if hasattr(t, "dim"):
        return [0.1] * t.dim
    if isinstance(t, sa.ARRAY):
        return [0.1]
    return "x"


async def _make(db, model, **given):
    vals = dict(given)
    for col in model.__table__.columns:
        if col.name in vals or col.primary_key:
            continue
        has_value = col.default is not None and getattr(col.default, 'arg', None) != ''
        if col.nullable or has_value or col.server_default is not None:
            continue
        if col.foreign_keys:
            raise AssertionError(f"{model.__name__}.{col.name} is a foreign key, pass it explicitly")
        vals[col.name] = f"s-{uuid.uuid4().hex[:12]}" if col.name == "slug" else _fill(col)
    row = model(**vals)
    db.add(row)
    await db.flush()
    return row


async def _fork(db, user):
    return await _make(db, Fork, user_id=user.id, idempotency_token=uuid.uuid4().hex)


async def _count(db, model, *where):
    return (await db.execute(select(sa.func.count()).select_from(model).where(*where))).scalar_one()


async def _one(db, model, *where):
    rows = (await db.execute(select(model).where(*where))).scalars().all()
    assert len(rows) == 1, (model.__name__, len(rows))
    return rows[0]


@pytest.mark.asyncio
async def test_copy_own_record_becomes_independent_private_copy():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None, text="body-1")
        fork = await _fork(db, me)
        idmap = await copy_records(db, fork, me, [("observation", src.id)])
        cp = await db.get(Observation, idmap[("observation", src.id)])
        assert cp.id != src.id and cp.user_id == me.id
        assert cp.visibility == "private" and cp.lab_id is None and cp.deleted_at is None
        assert cp.slug != src.slug and cp.text == "body-1"
        item = await _one(db, ForkItem, ForkItem.entity_type == "observation", ForkItem.entity_id == cp.id)
        assert (item.source_id, item.source_author_id, item.fork_id) == (src.id, me.id, fork.id)
        assert src.visibility == "private" and src.deleted_at is None


@pytest.mark.asyncio
async def test_copy_foreign_public_record_resets_verification_and_belongs_to_copier():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None, status="confirmed",
                          maturity=4)
        fork = await _fork(db, me)
        idmap = await copy_records(db, fork, me, [("hypothesis", src.id)])
        cp = await db.get(Hypothesis, idmap[("hypothesis", src.id)])
        assert cp.user_id == me.id and cp.visibility == "private"
        assert (cp.status, cp.maturity) == (Hypothesis.__table__.c.status.default.arg, 0)
        assert (cp.stability, cp.risk) == (src.stability, src.risk)
        assert (src.status, src.maturity) == ("confirmed", 4)
        assert src.user_id == author.id and src.visibility == "public"
        item = await _one(db, ForkItem, ForkItem.entity_type == "hypothesis", ForkItem.entity_id == cp.id)
        assert item.source_author_id == author.id
        assert (item.inherited["status"], item.inherited["maturity"]) == ("confirmed", 4)


@pytest.mark.asyncio
async def test_copy_denied_for_foreign_private_and_nothing_is_created():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        own = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None)
        secret = await _make(db, Observation, user_id=author.id, visibility="private", lab_id=None)
        fork = await _fork(db, me)
        with pytest.raises(ForkSourceDenied):
            await copy_records(db, fork, me, [("observation", own.id), ("observation", secret.id)])
        assert await _count(db, Observation) == 2
        assert await _count(db, ForkItem, ForkItem.fork_id == fork.id) == 0


@pytest.mark.asyncio
async def test_copy_denied_for_deleted_unknown_type_and_missing_id():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fc-me")
        gone = await _make(
            db, Observation, user_id=me.id, visibility="private", lab_id=None,
            deleted_at=_fill(Observation.__table__.c.deleted_at),
        )
        fork = await _fork(db, me)
        for bad in (("observation", gone.id), ("nonsense", 1), ("observation", 999999)):
            with pytest.raises(ForkSourceDenied):
                await copy_records(db, fork, me, [bad])
        assert await _count(db, Observation) == 1


@pytest.mark.asyncio
async def test_prediction_copy_is_marked_and_hypothesis_is_rewired():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fc-me")
        hyp = await _make(db, Hypothesis, user_id=me.id, visibility="private", lab_id=None)
        pred = await _make(
            db, Prediction, user_id=me.id, visibility="private", lab_id=None, confidence=80,
            hypothesis_id=hyp.id, reminder_sent=False, calibration_source=None,
        )
        both = await copy_records(db, await _fork(db, me), me, [("prediction", pred.id), ("hypothesis", hyp.id)])
        cp = await db.get(Prediction, both[("prediction", pred.id)])
        assert cp.calibration_source == "fork" and pred.calibration_source is None
        assert cp.reminder_sent is True and cp.confidence == 80 and cp.status == pred.status
        assert cp.hypothesis_id == both[("hypothesis", hyp.id)] != hyp.id
        alone = await copy_records(db, await _fork(db, me), me, [("prediction", pred.id)])
        cp2 = await db.get(Prediction, alone[("prediction", pred.id)])
        assert cp2.hypothesis_id is None and cp2.calibration_source == "fork"


@pytest.mark.asyncio
async def test_comments_are_archived_with_author_date_and_threads():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        other = await _mk_user(db, "fc-other")
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        old = _fill(EntityComment.__table__.c.created_at) - dt.timedelta(days=400)
        c1 = await _make(db, EntityComment, entity_type="observation", entity_id=src.id,
                         author_id=other.id, content="first", created_at=old)
        await _make(db, EntityComment, entity_type="observation", entity_id=src.id,
                    author_id=author.id, content="reply", parent_id=c1.id)
        fork = await _fork(db, me)
        idmap = await copy_records(db, fork, me, [("observation", src.id)])
        new_id = idmap[("observation", src.id)]
        copies = (await db.execute(select(EntityComment).where(
            EntityComment.entity_type == "observation", EntityComment.entity_id == new_id,
        ).order_by(EntityComment.id))).scalars().all()
        for c in copies:
            await db.refresh(c)
        assert [c.content for c in copies] == ["first", "reply"]
        assert [c.author_id for c in copies] == [other.id, author.id]
        assert copies[0].created_at == old and copies[0].parent_id is None
        assert copies[1].parent_id == copies[0].id != c1.id
        items = (await db.execute(select(ForkItem).where(
            ForkItem.fork_id == fork.id, ForkItem.entity_type == "comment"))).scalars().all()
        assert {i.source_author_id for i in items} == {other.id, author.id} and len(items) == 2
        assert await _count(db, EntityComment, EntityComment.entity_id == src.id) == 2


@pytest.mark.asyncio
async def test_tags_are_recreated_for_the_copier_and_reused():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        theirs = await _make(db, Tag, user_id=author.id, name="alpha")
        await _make(db, EntityTag, entity_type="observation", entity_id=src.id, tag_id=theirs.id)
        first = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        mine = await _one(db, Tag, Tag.user_id == me.id)
        assert mine.name == "alpha" and mine.id != theirs.id
        link = await _one(db, EntityTag, EntityTag.entity_type == "observation",
                          EntityTag.entity_id == first[("observation", src.id)])
        assert link.tag_id == mine.id
        await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        assert await _count(db, Tag, Tag.user_id == me.id) == 1
        assert await _count(db, Tag, Tag.user_id == author.id) == 1


@pytest.mark.asyncio
async def test_links_between_copied_records_are_rewired():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        other = await _mk_user(db, "fc-other")
        me = await _mk_user(db, "fc-me")
        a, b, c = [await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None) for _ in range(3)]
        def mk(uid, f, t):
            return _make(db, Link, user_id=uid, from_type="observation", from_id=f.id,
                         to_type="observation", to_id=t.id, link_type="supports")
        await mk(author.id, a, b)
        await mk(author.id, a, c)
        await mk(other.id, b, a)
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", a.id), ("observation", b.id)])
        mine = (await db.execute(select(Link).where(Link.user_id == me.id))).scalars().all()
        assert len(mine) == 1
        assert (mine[0].from_id, mine[0].to_id) == (idmap[("observation", a.id)], idmap[("observation", b.id)])
        assert await _count(db, Link, Link.user_id != me.id) == 3


@pytest.mark.asyncio
async def test_task_scales_are_copied_and_rewired():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        task = await _make(db, ResearchTask, user_id=author.id, visibility="public", lab_id=None)
        hyp = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None)
        scale = await _make(db, TaskScale, task_id=task.id, name="scale-1")
        await _make(db, TaskScaleHypothesis, task_scale_id=scale.id, hypothesis_id=hyp.id)
        both = await copy_records(db, await _fork(db, me), me, [("task", task.id), ("hypothesis", hyp.id)])
        new_scale = await _one(db, TaskScale, TaskScale.task_id == both[("task", task.id)])
        assert new_scale.id != scale.id and new_scale.name == "scale-1"
        th = await _one(db, TaskScaleHypothesis, TaskScaleHypothesis.task_scale_id == new_scale.id)
        assert th.hypothesis_id == both[("hypothesis", hyp.id)]
        alone = await copy_records(db, await _fork(db, me), me, [("task", task.id)])
        scale2 = await _one(db, TaskScale, TaskScale.task_id == alone[("task", task.id)])
        assert await _count(db, TaskScaleHypothesis, TaskScaleHypothesis.task_scale_id == scale2.id) == 0
        assert await _count(db, TaskScale, TaskScale.task_id == task.id) == 1


@pytest.mark.asyncio
async def test_stage_embedding_and_sources_are_copied_for_the_copier():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        stage = await _make(db, EntityStage, entity_type="observation", entity_id=src.id, user_id=author.id)
        await _make(db, EntityEmbedding, entity_type="observation", entity_id=src.id, user_id=author.id)
        await _make(db, SourceDocument, entity_type="observation", entity_id=src.id,
                    user_id=author.id, url="https://example.org/a")
        new_id = (await copy_records(db, await _fork(db, me), me, [("observation", src.id)]))[("observation", src.id)]
        flt = lambda m: (m.entity_type == "observation", m.entity_id == new_id)
        got = await _one(db, EntityStage, *flt(EntityStage))
        assert got.user_id == me.id and got.current_stage == stage.current_stage
        assert (await _one(db, EntityEmbedding, *flt(EntityEmbedding))).user_id == me.id
        doc = await _one(db, SourceDocument, *flt(SourceDocument))
        assert doc.user_id == me.id and doc.url == "https://example.org/a"


@pytest.mark.asyncio
async def test_personal_data_is_not_copied():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fc-author")
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)
        await _make(db, PersonalCoreAssignment, user_id=author.id, entity_type="observation", entity_id=src.id)
        await _make(db, UserCommentSeen, user_id=author.id, entity_type="observation", entity_id=src.id)
        await _make(db, ContentTranslation, entity_type="observation", entity_id=src.id, field="title")
        new_id = (await copy_records(db, await _fork(db, me), me, [("observation", src.id)]))[("observation", src.id)]
        for m in (PersonalCoreAssignment, UserCommentSeen, ContentTranslation):
            assert await _count(db, m, m.entity_type == "observation", m.entity_id == new_id) == 0


@pytest.mark.asyncio
async def test_duplicate_sources_are_copied_once():
    async with AsyncSessionLocal() as db:
        me = await _mk_user(db, "fc-me")
        src = await _make(db, Observation, user_id=me.id, visibility="private", lab_id=None)
        idmap = await copy_records(db, await _fork(db, me), me, [("observation", src.id), ("observation", src.id)])
        assert len(idmap) == 1 and await _count(db, Observation) == 2


@pytest.mark.asyncio
async def test_owner_personal_notes_and_replies_stay_out_of_other_peoples_copies():
    async with AsyncSessionLocal() as db:
        author, other, me = await _mk_user(db, "fn-author"), await _mk_user(db, "fn-other"), await _mk_user(db, "fn-me")
        src = await _make(db, Observation, user_id=author.id, visibility="public", lab_id=None)

        def say(who, text, parent=None):
            return _make(db, EntityComment, entity_type="observation", entity_id=src.id,
                         author_id=who.id, content=text, parent_id=parent)

        note = await say(author, "private note")
        await say(other, "reply to the note", note.id)
        talk = await say(other, "public talk")
        await say(author, "owner answer", talk.id)
        mine = await copy_records(db, await _fork(db, me), me, [("observation", src.id)])
        theirs = await copy_records(db, await _fork(db, author), author, [("observation", src.id)])

        async def texts(new_id):
            rows = (await db.execute(select(EntityComment).where(
                EntityComment.entity_type == "observation", EntityComment.entity_id == new_id,
            ).order_by(EntityComment.id))).scalars().all()
            return [c.content for c in rows]

        assert await texts(mine[("observation", src.id)]) == ["public talk", "owner answer"]
        assert await texts(theirs[("observation", src.id)]) == [
            "private note", "reply to the note", "public talk", "owner answer"]
        assert await _count(db, EntityComment, EntityComment.entity_id == src.id) == 4
