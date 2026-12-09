"""Обновления в оригинале веток человека (backend/docs/NOTIFICATIONS.md, раздел 5). Один пункт на ветку."""
from app.services import fork_updates
from app.services.notifications.registry import NotificationItem, register


class ForkUpdatesProvider:
    kind = "fork_updates"
    email_pref = "fork_updates"

    async def count(self, db, user) -> int:
        return await fork_updates.count_for(db, user.id)

    async def items(self, db, user, limit: int) -> list[NotificationItem]:
        changes = await fork_updates.fork_changes(db, user.id)
        await fork_updates._store(user.id, fork_updates.total(changes))
        return [
            NotificationItem(
                kind=self.kind, key=f"fork:{c['fork_id']}", entity_type=c["root_type"], entity_id=c["root_id"],
                title=c["title"], count=len(c["changed"]) + len(c["added"]), at=None,
                payload={"fork_id": c["fork_id"], "changed": len(c["changed"]), "added": len(c["added"])},
            )
            for c in changes[:limit]
        ]


register(ForkUpdatesProvider())
