"""Что изменилось в оригинале веток человека. Ничего не хранится: все считается из состояния при чтении,
право читать источник проверяется сейчас, на каждую запись (стал приватным: молчим, снова публичный: вернулось).
Проект: backend/docs/NOTIFICATIONS.md, раздел 5."""
import logging

from sqlalchemy import or_, select

from app.core.entity_registry import ENTITY_MODELS
from app.db.redis import redis_client
from app.models.fork import Fork, ForkDismissedSource, ForkItem
from app.models.social import Lab
from app.services.fork_content import content_hash
from app.services.fork_copy import TITLE_FIELD, load_forkable
from app.services.fork_graph import _candidates
from app.services.fork_hash import row_hash

log = logging.getLogger(__name__)

# Счет обходит граф источников и для ветки до 300 записей слишком дорог для опроса раз в 30 секунд.
CACHE_SECONDS = 300
Node = tuple[str, int]


def _key(user_id: int) -> str:
    return f"fork_updates:count:{user_id}"


async def drop_cache(user_id: int) -> None:
    try:
        await redis_client.delete(_key(user_id))
    except Exception:
        log.warning("fork_updates: cache not dropped", exc_info=True)


async def _root_row(db, etype: str | None, eid: int | None):
    """Корень ветки, если он жив. Копия в корзине больше не повод для уведомлений: вернется из корзины, вернется и счет."""
    if etype is None or eid is None:
        return None
    if etype == "lab":
        return await db.get(Lab, eid)
    model = ENTITY_MODELS.get(etype)
    row = await db.get(model, eid) if model is not None else None
    return row if row is not None and row.deleted_at is None else None


def _title(etype: str | None, row) -> str:
    if row is None:
        return ""
    if etype == "lab":
        return (getattr(row, "name", None) or "")[:80]
    return (getattr(row, TITLE_FIELD[etype], None) or "")[:80] if etype in TITLE_FIELD else ""


async def _live(db, items) -> list:
    """Строки происхождения, чьи копии не в корзине: о копии в корзине решать нечего, ее в счет не берем."""
    out = []
    for i in items:
        if i.entity_type in ENTITY_MODELS:
            copy = await db.get(ENTITY_MODELS[i.entity_type], i.entity_id)
            if copy is None or copy.deleted_at is not None:
                continue
        out.append(i)
    return out


async def _one_fork(db, fork: Fork) -> dict:
    root = await _root_row(db, fork.root_type, fork.root_id)
    if root is None:
        return {"fork_id": fork.id, "root_type": fork.root_type, "root_id": fork.root_id, "title": "",
                "changed": [], "added": [], "versions": {}}
    items = (await db.execute(select(ForkItem).where(ForkItem.fork_id == fork.id))).scalars().all()
    sources = {(i.source_type, i.source_id) for i in items}
    live = await _live(db, items)
    changed: list[Node] = []
    versions: dict[str, str] = {}  # хеш текущей версии каждой измененной записи: по нему отличаем новую правку той же записи
    for i in live:
        if i.entity_type not in ENTITY_MODELS:
            continue  # комментарии, результаты и сама лаборатория: в этой версии не сравниваются
        row = await load_forkable(db, fork.user_id, i.source_type, i.source_id)
        if row is None:
            continue  # источник удален или закрыт для этого человека: молчим
        cur = content_hash(row) if i.source_content_hash else None
        if cur is not None:
            base = i.source_content_hash
        else:  # старая ветка: сравниваем по полному хешу, возможен шум (лучше шум, чем молчание)
            cur, base = row_hash(row), i.source_row_hash
        if base is None or cur == base or cur == i.seen_source_hash:
            continue
        changed.append((i.source_type, i.source_id))
        versions[f"{i.source_type}:{i.source_id}"] = cur

    dismissed = {(d.source_type, d.source_id) for d in (await db.execute(
        select(ForkDismissedSource).where(ForkDismissedSource.fork_id == fork.id))).scalars().all()}
    skip = sources | dismissed
    added: set[Node] = set()
    if fork.source_type == "lab":
        for etype, model in ENTITY_MODELS.items():
            ids = (await db.execute(select(model.id).where(
                model.lab_id == fork.source_id, model.deleted_at.is_(None),
                or_(model.visibility == "public", model.user_id == fork.user_id)))).scalars().all()
            added |= {(etype, rid) for rid in ids if (etype, rid) not in skip}
    elif fork.source_type in ENTITY_MODELS:
        for i in live:
            if i.entity_type not in ENTITY_MODELS:
                continue
            row = await load_forkable(db, fork.user_id, i.source_type, i.source_id)
            if row is None:
                continue
            for node in await _candidates(db, (i.source_type, i.source_id), row):
                if node in skip or node in added:
                    continue
                if await load_forkable(db, fork.user_id, node[0], node[1]) is not None:
                    added.add(node)
    return {
        "fork_id": fork.id, "root_type": fork.root_type, "root_id": fork.root_id,
        "title": _title(fork.root_type, root),
        "changed": sorted(changed), "added": sorted(added), "versions": versions,
    }


async def fork_changes(db, user_id: int) -> list[dict]:
    """Ветки человека, у которых в оригинале есть что показать. Готовые ветки, без пустых."""
    forks = (await db.execute(
        select(Fork).where(Fork.user_id == user_id, Fork.state == "ready", Fork.root_type.is_not(None)).order_by(Fork.id)
    )).scalars().all()
    out = []
    for fork in forks:
        d = await _one_fork(db, fork)
        if d["changed"] or d["added"]:
            out.append(d)
    return out


def total(changes: list[dict]) -> int:
    return sum(len(c["changed"]) + len(c["added"]) for c in changes)


async def count_for(db, user_id: int) -> int:
    if CACHE_SECONDS > 0:
        try:
            cached = await redis_client.get(_key(user_id))
            if cached is not None:
                return int(cached)
        except Exception:
            log.warning("fork_updates: cache not read", exc_info=True)
    n = total(await fork_changes(db, user_id))
    await _store(user_id, n)
    return n


async def _store(user_id: int, n: int) -> None:
    if CACHE_SECONDS <= 0:
        return
    try:
        await redis_client.set(_key(user_id), n, ex=CACHE_SECONDS)
    except Exception:
        log.warning("fork_updates: cache not written", exc_info=True)
