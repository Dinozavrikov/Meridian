"""Удаление ветки: все ее копии уходят в корзину одной транзакцией.

Копии не удаляются физически (корзина бессрочная, их можно вернуть по одной).
Копия, которую уже убрали вручную или которая перестала быть своей, пропускается.
Копия, ставшая целью лаборатории, тоже пропускается: soft_delete_entity отказывает
по правилу цели, а один отказ не должен оставлять остальную ветку нетронутой."""
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fork import Fork, ForkItem
from app.models.user import User
from app.services.fork_copy import load_forkable
from app.services.soft_delete import soft_delete_entity


class ForkNotDeletable(Exception):
    """Ветка не в состоянии «готово»: копируемую отменяют, остальным удалять нечего."""


@dataclass
class ForkDeleteResult:
    deleted: int
    skipped: int


async def delete_fork(db: AsyncSession, user: User, fork: Fork) -> ForkDeleteResult:
    if fork.state == "deleted":
        return ForkDeleteResult(0, 0)
    if fork.state != "ready":
        raise ForkNotDeletable(fork.state)
    # Переход состояния первым и условным: параллельный второй вызов получит rowcount 0 и ничего не сделает.
    res = await db.execute(
        update(Fork).where(Fork.id == fork.id, Fork.state == "ready").values(state="deleted")
    )
    if res.rowcount == 0:
        await db.rollback()
        return ForkDeleteResult(0, 0)
    items = (await db.execute(
        select(ForkItem).where(ForkItem.fork_id == fork.id, ForkItem.entity_type != "comment").order_by(ForkItem.id)
    )).scalars().all()
    deleted = skipped = 0
    for it in items:
        row = await load_forkable(db, user.id, it.entity_type, it.entity_id)
        if row is None or row.user_id != user.id:
            skipped += 1
            continue
        try:
            await soft_delete_entity(db, it.entity_type, row, user, commit=False)
        except HTTPException:
            skipped += 1
            continue
        deleted += 1
    await db.commit()
    return ForkDeleteResult(deleted, skipped)
