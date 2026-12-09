"""Найденные противоречия, ожидающие вердикта: та же выборка, что у /contradictions/pending."""
from app.services.notifications.registry import NotificationItem, register


class ContradictionsProvider:
    kind = "contradictions"
    email_pref = None

    async def count(self, db, user) -> int:
        from app.api.v1.contradictions import pending_rows
        return len(await pending_rows(db, user))

    async def items(self, db, user, limit: int) -> list[NotificationItem]:
        from app.api.v1.contradictions import pending_rows
        return [
            NotificationItem(
                kind=self.kind, key=f"cf:{r.id}", entity_type=r.matched_entity_type, entity_id=r.matched_entity_id,
                title=(r.existing_quote or "")[:80], count=1, at=r.created_at,
                payload={
                    "feedback_id": r.id, "source_entity_type": r.source_entity_type,
                    "source_entity_id": r.source_entity_id, "existing_quote": r.existing_quote,
                    "new_quote": r.new_quote, "relation": r.relation, "confidence": r.confidence,
                },
            )
            for r in (await pending_rows(db, user))[:limit]
        ]


register(ContradictionsProvider())
