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


from app.models.entities import EntityHypothesis
from app.services.fork_graph import (
    ForkTooLarge, ForkUnreachable, build_manifest, manifest_sources, neighbors, preview_neighbors,
)


async def _obs(db, user, vis="public", **kw):
    return await _make(db, Observation, user_id=user.id, visibility=vis, lab_id=None, **kw)


async def _link(db, user, a, b):
    return await _make(db, Link, user_id=user.id, from_type="observation", from_id=a.id,
                       to_type="observation", to_id=b.id, link_type="supports")


def _ids(manifest):
    return {(i["type"], i["id"]): i["level"] for i in manifest["items"]}


def _o(row):
    return ("observation", row.id)


@pytest.mark.asyncio
async def test_default_manifest_is_root_and_direct_neighbours_only():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a, b, c, d = [await _obs(db, author) for _ in range(4)]
        await _link(db, author, a, b)
        await _link(db, author, b, c)
        await _link(db, author, b, d)
        m = await build_manifest(db, me, _o(a))
        assert _ids(m) == {_o(a): 0, _o(b): 1}
        assert manifest_sources(m) == [_o(a), _o(b)]


@pytest.mark.asyncio
async def test_picked_far_record_brings_the_path_to_the_root():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a, b, c, e, d = [await _obs(db, author) for _ in range(5)]
        await _link(db, author, a, b)
        await _link(db, author, b, c)
        await _link(db, author, c, e)
        await _link(db, author, b, d)
        m = await build_manifest(db, me, _o(a), extra=[_o(e)])
        assert _ids(m) == {_o(a): 0, _o(b): 1, _o(c): 2, _o(e): 3}


@pytest.mark.asyncio
async def test_inaccessible_and_deleted_neighbours_are_left_out():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a = await _obs(db, author)
        pub = await _obs(db, author)
        priv = await _obs(db, author, vis="private")
        gone = await _obs(db, author, deleted_at=_fill(Observation.__table__.c.deleted_at))
        for x in (pub, priv, gone):
            await _link(db, author, a, x)
        assert set(_ids(await build_manifest(db, me, _o(a)))) == {_o(a), _o(pub)}
        assert set(_ids(await build_manifest(db, author, _o(a)))) == {_o(a), _o(pub), _o(priv)}


@pytest.mark.asyncio
async def test_links_drawn_by_other_people_are_not_followed():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        other = await _mk_user(db, "fg-other")
        me = await _mk_user(db, "fg-me")
        a, x, y, z = [await _obs(db, author) for _ in range(4)]
        await _link(db, other, a, x)
        await _link(db, other, z, a)
        await _link(db, author, y, a)
        assert set(_ids(await build_manifest(db, me, _o(a)))) == {_o(a), _o(y)}


@pytest.mark.asyncio
async def test_hypothesis_prediction_task_relations_are_neighbours():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        hyp = await _make(db, Hypothesis, user_id=author.id, visibility="public", lab_id=None)
        pred = await _make(db, Prediction, user_id=author.id, visibility="public", lab_id=None, hypothesis_id=hyp.id)
        obs = await _obs(db, author)
        await _make(db, EntityHypothesis, parent_type="observation", parent_id=obs.id, hypothesis_id=hyp.id)
        task = await _make(db, ResearchTask, user_id=author.id, visibility="public", lab_id=None)
        scale = await _make(db, TaskScale, task_id=task.id)
        await _make(db, TaskScaleHypothesis, task_scale_id=scale.id, hypothesis_id=hyp.id)
        h = ("hypothesis", hyp.id)
        assert set(_ids(await build_manifest(db, me, h))) == {h, ("prediction", pred.id), _o(obs), ("task", task.id)}
        assert set(_ids(await build_manifest(db, me, ("prediction", pred.id)))) == {h, ("prediction", pred.id)}
        assert set(_ids(await build_manifest(db, me, ("task", task.id)))) == {h, ("task", task.id)}
        assert set(_ids(await build_manifest(db, me, _o(obs)))) == {h, _o(obs)}


@pytest.mark.asyncio
async def test_unreachable_or_inaccessible_pick_is_rejected():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a = await _obs(db, author)
        island = await _obs(db, author)
        hidden = await _obs(db, author, vis="private")
        await _link(db, author, a, hidden)
        for target in (island, hidden):
            with pytest.raises(ForkUnreachable):
                await build_manifest(db, me, _o(a), extra=[_o(target)])


@pytest.mark.asyncio
async def test_manifest_respects_the_item_limit():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a = await _obs(db, author)
        for _ in range(4):
            await _link(db, author, a, await _obs(db, author))
        with pytest.raises(ForkTooLarge) as err:
            await build_manifest(db, me, _o(a), max_items=3)
        assert (err.value.count, err.value.limit) == (5, 3)
        assert len((await build_manifest(db, me, _o(a), max_items=5))["items"]) == 5


@pytest.mark.asyncio
async def test_manifest_root_must_be_forkable():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        secret = await _obs(db, author, vis="private")
        gone = await _obs(db, me, vis="private", deleted_at=_fill(Observation.__table__.c.deleted_at))
        for bad in (_o(secret), _o(gone), ("nonsense", 1), ("observation", 999999)):
            with pytest.raises(ForkSourceDenied):
                await build_manifest(db, me, bad)


@pytest.mark.asyncio
async def test_manifest_copy_end_to_end_rewires_selected_records_only():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a, b, d = [await _obs(db, author) for _ in range(3)]
        c = await _obs(db, author, vis="private")
        await _link(db, author, a, b)
        await _link(db, author, a, c)
        await _link(db, author, b, d)
        m = await build_manifest(db, me, _o(a))
        idmap = await copy_records(db, await _fork(db, me), me, manifest_sources(m))
        assert set(idmap) == {_o(a), _o(b)}
        mine = (await db.execute(select(Link).where(Link.user_id == me.id))).scalars().all()
        assert [(l.from_id, l.to_id) for l in mine] == [(idmap[_o(a)], idmap[_o(b)])]
        assert await _count(db, Observation) == 6


@pytest.mark.asyncio
async def test_preview_lists_titles_of_next_level_only_accessible():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a = await _obs(db, author)
        b = await _obs(db, author, title="Title-b")
        hidden = await _obs(db, author, vis="private", title="Title-hidden")
        await _link(db, author, a, b)
        await _link(db, author, a, hidden)
        got = await preview_neighbors(db, me, _o(a))
        assert got == [{"type": "observation", "id": b.id, "title": "Title-b"}]
        assert [n for n in await neighbors(db, me, _o(a))] == [_o(b)]


@pytest.mark.asyncio
async def test_cycles_do_not_duplicate_or_loop():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "fg-author")
        me = await _mk_user(db, "fg-me")
        a, b = await _obs(db, author), await _obs(db, author)
        await _link(db, author, a, b)
        await _link(db, author, b, a)
        m = await build_manifest(db, me, _o(a), extra=[_o(b)])
        assert _ids(m) == {_o(a): 0, _o(b): 1}
