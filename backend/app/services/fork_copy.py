"""Record copying for forks.

Copies a set of records into the requesting user's private space together with
their database-only children, and rewires every internal reference to point at
the copies. Files (attachments, images) are copied by a separate step. The
caller owns the transaction and has already created the Fork row.
"""

from __future__ import annotations

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.fork_content import content_hash
from app.services.fork_hash import row_hash
from app.core.entity_registry import ENTITY_MODELS
from app.core.personal_notes import hidden_comment_ids
from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.core.slug import unique_slug_for
from app.models.entities import (
    EntityHypothesis,
    EntityStage,
    EntityTag,
    HypStatusHistory,
    Link,
    SourceDocument,
    Tag,
    TaskScale,
    TaskScaleHypothesis,
)
from app.models.fork import Fork, ForkItem
from app.models.social import EntityComment
from app.models.user import User
from app.services.calibration_source import FORK_SOURCE
from app.services.embeddings import copy_embedding
from app.services.fork_origin import parent_item
from app.services.terms import current_terms

# Field that names a record; its value seeds the slug of the copy.
TITLE_FIELD = {
    "observation": "title",
    "hypothesis": "name",
    "prediction": "title",
    "worldview": "belief",
    "question": "title",
    "task": "name",
}
_SKIP_ON_CLONE = ("id", "created_at", "updated_at")


class ForkSourceDenied(Exception):
    """The record does not exist, is deleted, or is not visible to the user."""

    def __init__(self, entity_type: str, entity_id: int) -> None:
        super().__init__(f"{entity_type} {entity_id} cannot be forked")
        self.entity_type = entity_type
        self.entity_id = entity_id


async def load_forkable(db: AsyncSession, user_id: int, etype: str, eid: int):
    """The record if it exists, is alive and is the user's own or public; otherwise None."""
    model = ENTITY_MODELS.get(etype)
    row = await db.get(model, eid) if model is not None else None
    if row is None or row.deleted_at is not None:
        return None
    return row if (row.user_id == user_id or row.visibility == "public") else None


def clone_row(row, **over):
    model = type(row)
    vals = {
        a.key: getattr(row, a.key)
        for a in sa_inspect(model).column_attrs
        if a.key not in _SKIP_ON_CLONE
    }
    vals.update(over)
    return model(**vals)


async def _all(db: AsyncSession, child_model, *where, order=None):
    """Read rows of a child table. Base records are read with explicit checks instead."""
    assert child_model not in ENTITY_MODELS.values(), "base records need access checks"
    stmt = select(child_model).where(*where)
    if order is not None:
        stmt = stmt.order_by(order)
    return (await db.execute(stmt)).scalars().all()


async def _my_tag(db: AsyncSession, user_id: int, name: str) -> Tag:
    tags = await _all(db, Tag, Tag.user_id == user_id, Tag.name == name)
    if tags:
        return tags[0]
    tag = Tag(user_id=user_id, name=name)
    db.add(tag)
    await db.flush()
    return tag


async def forkable_comments(db: AsyncSession, user_id: int, etype: str, row) -> list:
    """Комментарии, которые уедут в копию."""
    comments = await _all(
        db, EntityComment, EntityComment.entity_type == etype, EntityComment.entity_id == row.id,
        order=EntityComment.id,
    )
    if row.visibility != "public":
        # обсуждение непубличной записи: чужие слова наружу не выносим; архивные копии уже взяты из открытого
        return [c for c in comments if c.author_id == user_id or await parent_item(db, "comment", c.id)]
    if user_id == row.user_id:
        return comments
    # личные заметки владельца (и ответы на них) чужому не копируются
    hidden = await hidden_comment_ids(db, [(c.id, c.author_id, c.parent_id, c.stance) for c in comments], row.user_id)
    return [c for c in comments if c.id not in hidden]


async def lineage(db: AsyncSession, user_id: int, etype: str, row, above) -> tuple[int | None, str | None]:
    """(первый автор, перешедшие условия) будущей копии записи row; above — ее собственное происхождение."""
    origin = above.origin_author_id if above else row.user_id
    taken = await current_terms(db, etype, row.id) if row.user_id != user_id else None
    return origin, taken or (above.source_terms if above else None)




async def planned_idmap(db: AsyncSession, user_id: int, sources) -> dict[tuple[str, int], int]:
    """Ключи того же вида, что вернет copy_records, без записи: для расчета объема до запуска."""
    out: dict[tuple[str, int], int] = {}
    for etype, eid in sources:
        row = await load_forkable(db, user_id, etype, eid)
        if row is None:
            raise ForkSourceDenied(etype, eid)
        out[(etype, eid)] = eid
        for c in await forkable_comments(db, user_id, etype, row):
            out[("comment", c.id)] = c.id
    return out


async def copy_records(
    db: AsyncSession,
    fork: Fork,
    user: User,
    sources: list[tuple[str, int]],
    *,
    lab_id: int | None = None,
    visibility: str = "private",
    source_docs: dict[int, int] | None = None,
) -> dict[tuple[str, int], int]:
    """Copy records for `user`; return {(type, source_id): copy_id}.

    All sources are checked before anything is written, so a denied source
    leaves no partial copy behind. The caller commits.
    """
    await db.flush()
    wanted = list(dict.fromkeys((t, int(i)) for t, i in sources))
    rows = {}
    for key in wanted:
        etype, eid = key
        row = await load_forkable(db, user.id, etype, eid)
        if row is None:
            raise ForkSourceDenied(etype, eid)
        rows[key] = row

    idmap: dict[tuple[str, int], int] = {}
    copies = {}
    items: dict[tuple[str, int], ForkItem] = {}
    for key, row in rows.items():
        etype, eid = key
        over = {
            "user_id": user.id,
            "lab_id": lab_id,
            "visibility": visibility,
            "deleted_at": None,
            "slug": await unique_slug_for(db, type(row), getattr(row, TITLE_FIELD[etype])),
        }
        if etype == "hypothesis":
            over["is_onboarding"] = False
        if etype == "prediction":
            over.update(
                is_onboarding=False,
                calibration_source=FORK_SOURCE,
                reminder_sent=True,
                lab_signal_contribution=None,
                hypothesis_id=None,
            )
        above = await parent_item(db, etype, eid)
        origin, taken_terms = await lineage(db, user.id, etype, row, above)
        foreign = row.user_id != user.id
        inherited = None
        if above is not None and above.inherited is not None:
            inherited = {k: v for k, v in above.inherited.items() if k != "sources"}
        if foreign:
            inherited = {}
        if etype == "hypothesis":
            over.update(evidence_diversity_cache=None, diversity_computed_at=None)
            if foreign:
                # чужая проверка видна как унаследованная, своя начинается с нуля
                inherited = {"maturity": row.maturity, "status": row.status, "evidence_signal": row.evidence_signal}
                over.update(maturity=0, evidence_signal=0.0, status=type(row).__table__.c.status.default.arg)
        if etype == "prediction" and foreign and row.status in CLOSED_PREDICTION_STATUSES:
            inherited = {"closed": True}
            over["signal_contribution"] = 0.0
        copy = clone_row(row, **over)
        db.add(copy)
        await db.flush()
        idmap[key] = copy.id
        copies[key] = copy
        items[key] = ForkItem(
            fork_id=fork.id,
            entity_type=etype,
            entity_id=copy.id,
            source_type=etype,
            source_id=eid,
            source_author_id=row.user_id,
            origin_author_id=origin,
            inherited=inherited,
            source_terms=taken_terms,
            source_row_hash=row_hash(row), source_content_hash=content_hash(row),
        )
        db.add(items[key])

    for (etype, eid), row in rows.items():
        if etype == "prediction" and row.hypothesis_id is not None:
            copies[(etype, eid)].hypothesis_id = idmap.get(("hypothesis", row.hypothesis_id))

    scale_map: dict[int, int] = {}
    for key, row in rows.items():
        etype, eid = key
        new_id = idmap[key]
        sources = []
        for model in (EntityStage, SourceDocument):
            for child in await _all(
                db, model, model.entity_type == etype, model.entity_id == eid
            ):
                made = clone_row(child, entity_id=new_id, user_id=user.id)
                db.add(made)
                if model is SourceDocument:
                    sources.append((child.id, made))
        await db.flush()
        if source_docs is not None:  # старый id источника -> id копии: нужно ссылкам результатов
            source_docs.update({old: made.id for old, made in sources})
        above = await parent_item(db, etype, eid)
        before = set((above.inherited or {}).get("sources", [])) if above else set()
        taken = [m.id for old, m in sources if row.user_id != user.id or old in before]
        if taken:
            items[key].inherited = {**(items[key].inherited or {}), "sources": taken}
        await copy_embedding(db, etype, eid, new_id, user.id)
        for et in await _all(db, EntityTag, EntityTag.entity_type == etype, EntityTag.entity_id == eid):
            tag = await db.get(Tag, et.tag_id)
            mine = await _my_tag(db, user.id, tag.name)
            db.add(EntityTag(entity_type=etype, entity_id=new_id, tag_id=mine.id))
        comment_map: dict[int, int] = {}
        for c in await forkable_comments(db, user.id, etype, row):
            cc = clone_row(
                c,
                entity_id=new_id,
                parent_id=comment_map.get(c.parent_id),
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            db.add(cc)
            await db.flush()
            comment_map[c.id] = cc.id
            above = await parent_item(db, "comment", c.id)
            idmap[("comment", c.id)] = cc.id
            db.add(
                ForkItem(
                    fork_id=fork.id,
                    entity_type="comment",
                    entity_id=cc.id,
                    source_type="comment",
                    source_id=c.id,
                    source_author_id=c.author_id,
                    origin_author_id=above.origin_author_id if above else c.author_id,
                )
            )
        if etype == "hypothesis":
            history = await _all(
                db, HypStatusHistory, HypStatusHistory.hypothesis_id == eid, order=HypStatusHistory.id
            )
            if row.user_id == user.id:
                for h in history:
                    db.add(clone_row(h, hypothesis_id=new_id))
            else:
                items[key].inherited = {**items[key].inherited, "history": [[h.status, h.changed_at] for h in history]}
        if etype == "task":
            for s in await _all(db, TaskScale, TaskScale.task_id == eid):
                sc = clone_row(s, task_id=new_id)
                db.add(sc)
                await db.flush()
                scale_map[s.id] = sc.id

    for (etype, eid), row in rows.items():
        new_id = idmap[(etype, eid)]
        for eh in await _all(
            db, EntityHypothesis, EntityHypothesis.parent_type == etype, EntityHypothesis.parent_id == eid
        ):
            hyp = idmap.get(("hypothesis", eh.hypothesis_id))
            if hyp is not None:
                db.add(clone_row(eh, parent_id=new_id, hypothesis_id=hyp))
        for link in await _all(db, Link, Link.from_type == etype, Link.from_id == eid):
            target = idmap.get((link.to_type, link.to_id))
            if target is None:
                continue
            if link.user_id != row.user_id:
                continue
            db.add(clone_row(link, user_id=user.id, from_id=new_id, to_id=target))
    for old_scale, new_scale in scale_map.items():
        for th in await _all(db, TaskScaleHypothesis, TaskScaleHypothesis.task_scale_id == old_scale):
            hyp = idmap.get(("hypothesis", th.hypothesis_id))
            if hyp is not None:
                db.add(clone_row(th, task_scale_id=new_scale, hypothesis_id=hyp))

    await db.flush()
    return idmap
