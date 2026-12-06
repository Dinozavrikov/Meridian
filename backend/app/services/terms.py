"""Выдача условий на публичные записи: запись стала публичной, значит она под CC BY-SA 4.0.

Выдачи только добавляются: открытую лицензию нельзя отозвать, история должна это показывать.
Копия публичной записи несет те же условия, потому что публична и ее оригинал.
"""
from sqlalchemy import event, insert, inspect, select

from app.core.entity_registry import ENTITY_MODELS
from app.core.record_terms import PUBLIC_TERMS
from app.db.session import AppSession
from app.models.fork import RecordLicense

_TYPE_OF = {model: etype for etype, model in ENTITY_MODELS.items()}


def _latest(entity_type: str, entity_id: int):
    return (select(RecordLicense.code)
            .where(RecordLicense.entity_type == entity_type, RecordLicense.entity_id == entity_id)
            .order_by(RecordLicense.id.desc()).limit(1))


async def current_terms(db, entity_type: str, entity_id: int) -> str | None:
    return (await db.execute(_latest(entity_type, entity_id))).scalar_one_or_none()


@event.listens_for(AppSession, "after_flush")
def _grant_on_publication(session, flush_context) -> None:
    """Запись стала публичной: она получает условия. Одно место на все пути публикации.
    Ранее выданное не трогаем и не дублируем."""
    changed = [(o, True) for o in session.new] + [(o, False) for o in session.dirty]
    for obj, is_new in changed:
        etype = _TYPE_OF.get(type(obj))
        if etype is None or obj.visibility != "public" or obj.deleted_at is not None:
            continue
        if not is_new and not inspect(obj).attrs.visibility.history.added:
            continue
        conn = session.connection()
        if conn.execute(_latest(etype, obj.id)).first() is not None:
            continue
        conn.execute(insert(RecordLicense).values(entity_type=etype, entity_id=obj.id, code=PUBLIC_TERMS,
                                                  granted_by=obj.user_id))
