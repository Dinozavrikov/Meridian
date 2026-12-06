"""Публикация копий одной ветки: список с последствиями и открытие выбранного одной транзакцией."""
from sqlalchemy import select

from app.core.prediction_status import CLOSED_PREDICTION_STATUSES
from app.models.fork import Fork, ForkItem
from app.models.user import User
from app.services.fork_copy import TITLE_FIELD, load_forkable
from app.services.visibility_change import apply_visibility

BLOCK_IN_LAB = "in_lab"


class PublishDenied(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _blocked(db, entity_type: str, row) -> str | None:
    if row.visibility == "public":
        return None
    if row.lab_id is not None:
        return BLOCK_IN_LAB  # публикация вынесла бы запись из лаборатории: только по одной, осознанно
    return None


async def _copies(db, user: User, fork: Fork) -> dict:
    """Живые собственные копии ветки по (тип, id)."""
    items = (await db.execute(
        select(ForkItem).where(ForkItem.fork_id == fork.id, ForkItem.entity_type != "comment").order_by(ForkItem.id)
    )).scalars().all()
    out = {}
    for it in items:
        row = await load_forkable(db, user.id, it.entity_type, it.entity_id)
        if row is not None and row.user_id == user.id:
            out[(it.entity_type, it.entity_id)] = row
    return out


async def publication_plan(db, user: User, fork: Fork) -> list[dict]:
    return [
        {"type": etype, "id": eid, "title": getattr(row, TITLE_FIELD[etype]), "visibility": row.visibility,
         "blocked": await _blocked(db, etype, row), "irreversible": etype == "prediction" and row.status in CLOSED_PREDICTION_STATUSES}
        for (etype, eid), row in (await _copies(db, user, fork)).items()
    ]


async def publish(db, user: User, fork: Fork, wanted: list[tuple[str, int]]) -> int:
    """wanted: (тип, id). Все проверяется до первого изменения: опубликованное не отозвать."""
    copies = await _copies(db, user, fork)
    chosen = []
    for etype, eid in wanted:
        row = copies.get((etype, eid))
        if row is None:
            raise PublishDenied("not_in_branch")
        if row.visibility == "public":
            continue
        reason = await _blocked(db, etype, row)
        if reason:
            raise PublishDenied(reason)
        chosen.append((etype, row))
    for etype, row in chosen:
        await apply_visibility(db, etype, row, "public", None, user.id)
    await db.commit()
    return len(chosen)
