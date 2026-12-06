"""Архивные копии чужих комментариев в ветках.

Копия сохраняет автора оригинала, поэтому по авторству ее не отличить: признак живет в
fork_items. Комментарий самого владельца ветки, попавший в копию, архивным не считается."""
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.entity_registry import get_system_user_id
from app.models.fork import Fork, ForkItem
from app.models.i18n import ContentTranslation
from app.models.social import EntityComment


def _archived(*columns):
    copy = aliased(EntityComment)   # псевдоним: запрос вкладывается в выборки по EntityComment
    return (select(*columns)
            .select_from(ForkItem)
            .join(Fork, Fork.id == ForkItem.fork_id)
            .join(copy, copy.id == ForkItem.entity_id)
            .where(ForkItem.entity_type == "comment", copy.author_id != Fork.user_id))


def archived_ids_stmt():
    return _archived(ForkItem.entity_id)


async def archived_owner(db: AsyncSession, comment_id: int) -> int | None:
    """Владелец ветки, если комментарий является архивной копией; иначе None."""
    return await db.scalar(_archived(Fork.user_id).where(ForkItem.entity_id == comment_id))


async def remove_copy(db: AsyncSession, comment: EntityComment) -> None:
    """Стирает содержимое копии, оставляя строку-заглушку: ответы под ней живут дальше.
    Позиция (stance) остается в базе: по ней отличают обсуждение от личных заметок. Коммит за вызывающим."""
    if comment.removed_at is not None:
        return
    comment.content = ""
    comment.source = None
    comment.removed_at = datetime.now(timezone.utc)
    await db.execute(delete(ContentTranslation).where(
        ContentTranslation.entity_type == "comment", ContentTranslation.entity_id == comment.id))


async def detach_archived_copies(db: AsyncSession, author_id: int) -> None:
    """Перед удалением аккаунта: архивные копии его комментариев становятся заглушками и переходят
    системному пользователю, иначе каскад по автору стер бы их вместе с чужими ответами. Коммит за вызывающим."""
    rows = (await db.execute(select(EntityComment).where(
        EntityComment.author_id == author_id, EntityComment.id.in_(archived_ids_stmt())))).scalars().all()
    if not rows:
        return
    system_id = await get_system_user_id(db)
    for c in rows:
        await remove_copy(db, c)
        c.author_id = system_id
    await db.flush()
