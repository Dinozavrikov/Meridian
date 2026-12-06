"""Личные заметки владельца на публичной/лабораторной записи.

Правило одно на всё приложение: корневой комментарий ВЛАДЕЛЬЦА записи без позиции (stance IS NULL) — его заметка
для себя, как и любой ответ на такую заметку. Остальное — обсуждение. Видит заметки только владелец; в счётчик
обсуждения они не входят. Использовать здесь, а не переписывать условие по месту (иначе одно место отстанет)."""
from typing import Iterable, Optional


def personal_comment_ids(rows: Iterable[tuple], owner_id: Optional[int], seeds: set | frozenset = frozenset()) -> set[int]:
    """rows — кортежи (id, author_id, parent_id, stance) комментариев ОДНОЙ записи. Родитель создан раньше ребенка
    (id растет), поэтому одного прохода по возрастанию id хватает и для цепочек ответов. seeds скрыты изначально."""
    hidden: set[int] = set()
    for cid, author_id, parent_id, stance in sorted(rows):
        if (owner_id is not None and author_id == owner_id and stance is None and parent_id is None) \
                or parent_id in hidden or cid in seeds:
            hidden.add(cid)
    return hidden


async def foreign_archived_ids(db, rows: list, owner_id: Optional[int]) -> set[int]:
    """Архивные копии чужих слов в ветке: их автор не разрешал показывать их дальше.
    Убранная копия (пустая заглушка) чужих слов уже не содержит и скрытой не считается. rows — (id, author_id, ...)."""
    from sqlalchemy import select
    from app.models.fork import ForkItem
    from app.models.social import EntityComment
    foreign = [r[0] for r in rows if r[1] != owner_id]
    if not foreign:
        return set()
    stmt = select(ForkItem.entity_id).where(ForkItem.entity_type == "comment", ForkItem.entity_id.in_(foreign))
    stmt = stmt.join(EntityComment, EntityComment.id == ForkItem.entity_id).where(EntityComment.removed_at.is_(None))
    return set((await db.execute(stmt)).scalars().all())


async def hidden_comment_ids(db, rows: Iterable[tuple], owner_id: Optional[int]) -> set[int]:
    """Все, что видит только владелец записи: личные заметки, архивные чужие копии и ответы под ними."""
    rows = list(rows)
    return personal_comment_ids(rows, owner_id, await foreign_archived_ids(db, rows, owner_id))


async def is_foreign_archived(db, comment, owner_id: Optional[int]) -> bool:
    return bool(await foreign_archived_ids(db, [(comment.id, comment.author_id)], owner_id))


async def comment_hidden_from(db, comment, owner_id: Optional[int], viewer_id: Optional[int]) -> bool:
    """Поштучная проверка (перевод, ответ, репост); то же правило, что в hidden_comment_ids."""
    from app.models.social import EntityComment
    if viewer_id is not None and viewer_id == owner_id:
        return False
    root = comment
    for _ in range(100):   # защита от цикла; реальная глубина ответов мала
        if await is_foreign_archived(db, root, owner_id):
            return True
        if root.parent_id is None:
            break
        parent = await db.get(EntityComment, root.parent_id)
        if parent is None:
            break
        root = parent
    return owner_id is not None and root.parent_id is None and root.author_id == owner_id and root.stance is None
