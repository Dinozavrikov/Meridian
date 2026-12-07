"""Удаление ветки: все ее копии уходят в корзину одной транзакцией.

Копии не удаляются физически (корзина бессрочная, их можно вернуть по одной).
Копия, которую уже убрали вручную или которая перестала быть своей, пропускается.
Копия, ставшая целью лаборатории, тоже пропускается: soft_delete_entity отказывает
по правилу цели, а один отказ не должен оставлять остальную ветку нетронутой."""
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fork import Fork, ForkItem
from app.models.social import Lab, LabMember
from app.models.user import User
from app.services.fork_copy import load_forkable
from app.services.lab_delete import erase_lab
from app.services.soft_delete import soft_delete_entity


class ForkNotDeletable(Exception):
    """Ветка не в состоянии «готово»: копируемую отменяют, остальным удалять нечего."""


@dataclass
class ForkDeleteResult:
    deleted: int
    skipped: int
    lab: str | None = None  # ветка лаборатории: "deleted", "kept" или "missing"; у ветки записи None


async def _remove_lab(db: AsyncSession, user: User, fork: Fork) -> str:
    """Лаборатория ветки уходит, если в ней нет никого, кроме владельца-сделавшего fork. Иначе остается:
    чужих людей молча не удаляем."""
    item = (await db.execute(
        select(ForkItem).where(ForkItem.fork_id == fork.id, ForkItem.entity_type == "lab")
    )).scalar_one_or_none()
    lab = await db.get(Lab, item.entity_id) if item is not None else None
    if lab is None:
        return "missing"
    if lab.owner_id != user.id:
        return "kept"
    others = await db.scalar(
        select(func.count()).select_from(LabMember).where(LabMember.lab_id == lab.id, LabMember.user_id != user.id)
    )
    if others:
        return "kept"
    await erase_lab(db, lab)
    await db.flush()
    return "deleted"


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
        select(ForkItem).where(ForkItem.fork_id == fork.id, ForkItem.entity_type.notin_(("comment", "lab", "result"))).order_by(ForkItem.id)
    )).scalars().all()
    deleted = skipped = 0
    refused: list[ForkItem] = []
    for it in items:
        row = await load_forkable(db, user.id, it.entity_type, it.entity_id)
        if row is None or row.user_id != user.id:
            skipped += 1
            continue
        try:
            await soft_delete_entity(db, it.entity_type, row, user, commit=False)
        except HTTPException:
            refused.append(it)
            continue
        deleted += 1
    lab_state = None
    if fork.source_type == "lab":
        lab_state = await _remove_lab(db, user, fork)
    if lab_state in ("deleted", "missing"):
        # без лаборатории правило цели больше не мешает: добираем отказавших (цель-копию)
        for it in refused:
            row = await load_forkable(db, user.id, it.entity_type, it.entity_id)
            if row is None or row.user_id != user.id:
                skipped += 1
                continue
            await db.refresh(row)
            try:
                await soft_delete_entity(db, it.entity_type, row, user, commit=False)
                deleted += 1
            except HTTPException:
                skipped += 1
    else:
        skipped += len(refused)
    await db.commit()
    return ForkDeleteResult(deleted, skipped, lab_state)
