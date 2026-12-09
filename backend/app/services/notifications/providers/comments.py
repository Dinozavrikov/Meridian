"""Непрочитанные комментарии: та же функция, что у /comments/unread/summary, поэтому числа не расходятся."""
from app.services.notifications.registry import NotificationItem, register


class CommentsProvider:
    kind = "comments"
    email_pref = "comments"

    async def _rows(self, db, user):
        from app.api.v1.comments import unread_items  # позже: вынести функции доступа в services
        return await unread_items(db, user)

    async def count(self, db, user) -> int:
        return sum(i.count for i in await self._rows(db, user))

    async def items(self, db, user, limit: int) -> list[NotificationItem]:
        return [
            NotificationItem(
                kind=self.kind, key=f"{i.entity_type}:{i.entity_id}", entity_type=i.entity_type,
                entity_id=i.entity_id, title=i.entity_title, count=i.count, at=i.last_at,
                payload={"slug": i.entity_slug, "last_content": i.last_content, "last_author": i.last_author},
            )
            for i in (await self._rows(db, user))[:limit]
        ]


register(CommentsProvider())
