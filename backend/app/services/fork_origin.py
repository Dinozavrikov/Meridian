"""Происхождение копий и граница своей проверки. См. backend/docs/FORKING.md.

ForkItem.inherited не NULL: запись пришла с чужой проверкой. Она видна, но в сигнал зрелости и в индекс
разнообразия доказательств владельца копии не идет.
"""
from sqlalchemy import select

from app.models.fork import ForkItem


async def parent_item(db, entity_type: str, entity_id: int) -> ForkItem | None:
    """Происхождение записи, если она сама копия."""
    stmt = select(ForkItem).where(ForkItem.entity_type == entity_type, ForkItem.entity_id == entity_id)
    return (await db.execute(stmt)).scalar_one_or_none()


def _inherited(entity_type: str):
    return select(ForkItem.entity_id).where(ForkItem.entity_type == entity_type, ForkItem.inherited.is_not(None))


def not_inherited(model, entity_type: str):
    return model.id.not_in(_inherited(entity_type))


def not_closed_before_fork(model):
    """Прогноз, закрытый чужим человеком до ветвления, не проверка владельца копии."""
    return model.id.not_in(_inherited("prediction").where(ForkItem.inherited.has_key("closed")))


async def inherited_source_ids(db, hypothesis_id: int) -> set[int]:
    item = await parent_item(db, "hypothesis", hypothesis_id)
    return set(((item.inherited if item else None) or {}).get("sources", []))
