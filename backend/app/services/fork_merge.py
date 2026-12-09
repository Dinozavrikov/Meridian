"""Слияние: решения человека по обновлениям оригинала его ветки. Автоналожения нет: человек видит обе версии и
решает по каждой записи. Проект: backend/docs/NOTIFICATIONS.md, раздел 5."""
from app.core.entity_registry import ENTITY_MODELS
from app.core.lab_access import visibility_from_lab
from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.core.text_fields import RICH_TEXT_FIELDS
from app.models.fork import Fork, ForkDismissedSource, ForkItem
from app.services.fork_content import CONTENT_FIELDS, content_hash
from app.services.fork_copy import (
    EntityHypothesis, ForkSourceDenied, Link, TITLE_FIELD, _all, clone_row, copy_records, load_forkable,
)
from app.services.fork_graph import FORK_MAX_ITEMS
from app.services.fork_hash import row_hash
from app.services.fork_mentions import remap_html
from app.services.fork_runner import FORK_MAX_BYTES, copy_comment_images, copy_files, discard_files, planned_size
from app.services.fork_updates import _one_fork, drop_cache
from app.services.row_snapshot import json_safe
from sqlalchemy import select


class MergeError(Exception):
    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


async def owned_fork(db, user, fork_id: int) -> Fork:
    """Ветку видит и решает по ней только ее владелец; чужая и неготовая выглядят как несуществующие."""
    fork = await db.get(Fork, fork_id)
    if fork is None or fork.user_id != user.id or fork.state != "ready":
        raise MergeError("not_found", 404)
    return fork


async def _items(db, fork: Fork) -> list[ForkItem]:
    return (await db.execute(select(ForkItem).where(ForkItem.fork_id == fork.id))).scalars().all()


def _idmap(items) -> dict[tuple[str, int], int]:
    return {(i.source_type, i.source_id): i.entity_id for i in items if i.entity_type in ENTITY_MODELS}


def _rich(model) -> frozenset:
    return RICH_TEXT_FIELDS.get(model.__name__, frozenset())


def _title(etype: str, row) -> str:
    return (getattr(row, TITLE_FIELD[etype], None) or "")[:120]


def postprocess_text(etype: str, row) -> str | None:
    """Тот же текст, что роуты правки отдают в постобработку (вектор, проверка противоречий)."""
    if etype == "hypothesis":
        return f"{row.name}. {row.description}"
    if etype in ("observation", "prediction"):
        return row.text
    if etype == "question":
        return f"{row.title}. {row.text}"
    if etype == "worldview":
        return row.belief
    return None


async def updates_view(db, user, fork: Fork) -> dict:
    d = await _one_fork(db, fork)
    items = await _items(db, fork)
    idmap = _idmap(items)
    by_source = {(i.source_type, i.source_id): i for i in items}
    changed = []
    for etype, eid in d["changed"]:
        item = by_source[(etype, eid)]
        src = await load_forkable(db, user.id, etype, eid)
        model = ENTITY_MODELS[etype]
        copy = await db.get(model, item.entity_id)
        if src is None or copy is None or copy.deleted_at is not None:
            continue
        rich = _rich(model)
        fields = []
        for f in CONTENT_FIELDS[etype]:
            theirs = getattr(src, f)
            if f in rich:
                theirs = remap_html(theirs, idmap)  # сравниваем с тем, что стало бы после принятия
            mine = getattr(copy, f)
            if mine != theirs:
                fields.append({"field": f, "mine": json_safe(mine), "theirs": json_safe(theirs)})
        changed.append({
            "type": etype, "id": eid, "copy_id": copy.id, "title": _title(etype, copy), "fields": fields,
            "closed": etype == "prediction" and copy.status in CLOSED_PREDICTION_STATUSES,
        })
    added = []
    for etype, eid in d["added"]:
        row = await load_forkable(db, user.id, etype, eid)
        if row is not None:
            added.append({"type": etype, "id": eid, "title": _title(etype, row)})
    return {"fork_id": fork.id, "root_type": fork.root_type, "root_id": fork.root_id, "title": d["title"],
            "changed": changed, "added": added}


def _baseline(item: ForkItem, source) -> None:
    """База сравнения становится текущей версией оригинала: о ней решение принято."""
    item.source_content_hash = content_hash(source)
    item.source_row_hash = row_hash(source)
    item.seen_source_hash = None


async def _changed_item(db, user, fork: Fork, etype: str, eid: int):
    if etype not in ENTITY_MODELS:
        raise MergeError("not_found", 404)
    item = (await db.execute(select(ForkItem).where(
        ForkItem.fork_id == fork.id, ForkItem.source_type == etype, ForkItem.source_id == eid,
        ForkItem.entity_type == etype))).scalar_one_or_none()
    source = await load_forkable(db, user.id, etype, eid)
    if item is None or source is None:
        raise MergeError("not_found", 404)
    return item, source


async def keep(db, user, fork: Fork, etype: str, eid: int) -> None:
    item, source = await _changed_item(db, user, fork, etype, eid)
    _baseline(item, source)
    await db.commit()
    await drop_cache(user.id)


async def accept(db, user, fork: Fork, etype: str, eid: int) -> tuple[int, str | None]:
    """Поля содержимого копии заменяются полями оригинала простым присваиванием: журнал событий запишет правку,
    а откат правок ее отменит (поля входят в UNDOABLE_FIELDS). Ссылки в тексте переписываются на копии ветки."""
    item, source = await _changed_item(db, user, fork, etype, eid)
    model = ENTITY_MODELS[etype]
    copy = await db.get(model, item.entity_id)
    if copy is None or copy.deleted_at is not None or copy.user_id != user.id:
        raise MergeError("copy_missing", 404)
    if etype == "prediction" and copy.status in CLOSED_PREDICTION_STATUSES:
        raise MergeError("closed")  # закрытый прогноз заморожен: его можно только оставить
    idmap = _idmap(await _items(db, fork))
    rich = _rich(model)
    for f in CONTENT_FIELDS[etype]:
        value = getattr(source, f)
        if f in rich:
            value = remap_html(value, idmap)
        if getattr(copy, f) != value:
            setattr(copy, f, value)
    _baseline(item, source)
    text = postprocess_text(etype, copy)
    copy_id = copy.id
    await db.commit()
    await drop_cache(user.id)
    return copy_id, text


async def dismiss(db, user, fork: Fork, etype: str, eid: int) -> None:
    exists = (await db.execute(select(ForkDismissedSource.id).where(
        ForkDismissedSource.fork_id == fork.id, ForkDismissedSource.source_type == etype,
        ForkDismissedSource.source_id == eid))).first()
    if exists is not None:
        return  # уже скрыта: повтор (двойной клик) безвреден
    if (etype, eid) not in set((await _one_fork(db, fork))["added"]):
        raise MergeError("not_found", 404)
    db.add(ForkDismissedSource(fork_id=fork.id, source_type=etype, source_id=eid))
    await db.commit()
    await drop_cache(user.id)


async def add(db, user, fork: Fork, etype: str, eid: int) -> int:
    """Скопировать новую запись оригинала в ветку: со связями с уже скопированными записями. Ссылки в тексте
    переписываются только у новой копии: старые копии не трогаем, номера оригинала и копий могут совпасть."""
    if etype not in ENTITY_MODELS or (etype, eid) not in set((await _one_fork(db, fork))["added"]):
        raise MergeError("not_found", 404)
    old = _idmap(await _items(db, fork))
    if len(old) + 1 > FORK_MAX_ITEMS:
        raise MergeError("too_large", 413)
    lab_id, visibility = (fork.root_id, visibility_from_lab(False)) if fork.root_type == "lab" else (None, "private")
    written: list[str] = []
    try:
        try:
            new = await copy_records(db, fork, user, [(etype, eid)], lab_id=lab_id, visibility=visibility)
        except ForkSourceDenied:
            raise MergeError("not_found", 404)
        new_id = new[(etype, eid)]
        full = {**old, **new}
        model = ENTITY_MODELS[etype]
        src = await load_forkable(db, user.id, etype, eid)
        copy = await db.get(model, new_id)
        if etype == "prediction" and src.hypothesis_id is not None:
            copy.hypothesis_id = full.get(("hypothesis", src.hypothesis_id))
        for link in await _all(db, Link, Link.from_type == etype, Link.from_id == eid):
            target = old.get((link.to_type, link.to_id))
            if target is not None and link.user_id == src.user_id:
                db.add(clone_row(link, user_id=user.id, from_id=new_id, to_id=target))
        for link in await _all(db, Link, Link.to_type == etype, Link.to_id == eid):
            other = old.get((link.from_type, link.from_id))
            if other is None:
                continue
            other_row = await db.get(ENTITY_MODELS[link.from_type], link.from_id)
            if other_row is not None and link.user_id == other_row.user_id:
                db.add(clone_row(link, user_id=user.id, from_id=other, to_id=new_id))
        if etype == "hypothesis":
            for eh in await _all(db, EntityHypothesis, EntityHypothesis.hypothesis_id == eid):
                parent = old.get((eh.parent_type, eh.parent_id))
                if parent is not None:
                    db.add(clone_row(eh, hypothesis_id=new_id, parent_id=parent))
        else:
            for eh in await _all(db, EntityHypothesis, EntityHypothesis.parent_type == etype,
                                 EntityHypothesis.parent_id == eid):
                hyp = old.get(("hypothesis", eh.hypothesis_id))
                if hyp is not None:
                    db.add(clone_row(eh, parent_id=new_id, hypothesis_id=hyp))
        for f in _rich(model):
            value = getattr(copy, f)
            fixed = remap_html(value, full)
            if fixed != value:
                setattr(copy, f, fixed)
        await db.flush()
        _, total = await planned_size(db, new)
        if total > FORK_MAX_BYTES:
            raise MergeError("too_large", 413)
        r1 = await copy_files(db, user, new, max_bytes=FORK_MAX_BYTES)
        written = list(r1.written)
        r2 = await copy_comment_images(db, user, new, max_bytes=FORK_MAX_BYTES)
        written.extend(r2.written)
        await db.commit()
    except Exception:
        await db.rollback()
        discard_files(written)
        raise
    await drop_cache(user.id)
    return new_id
