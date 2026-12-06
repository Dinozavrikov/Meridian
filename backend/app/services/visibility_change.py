"""Смена видимости записи: общий путь для одиночной смены и публикации ветки."""
from app.core.lab_access import (ensure_prediction_visibility_not_frozen, reset_shares_on_visibility_change,
                                 resolve_lab_attachment)


async def apply_visibility(db, entity_type: str, obj, visibility: str, lab_id: int | None, user_id: int) -> None:
    """Права на саму запись проверяет вызывающий. Без commit."""
    # lab_id живет только вместе с видимостью «Лаборатория»: иначе запись унесет «залипшую» лабу
    lab_id = lab_id if visibility == "lab" else None
    new_visibility = await resolve_lab_attachment(db, lab_id, visibility, user_id)
    if entity_type == "prediction":
        ensure_prediction_visibility_not_frozen(obj, new_visibility, lab_id)
    # Согласия на открытие через связь и событие visibility_changed — в одной общей функции (до присваивания).
    await reset_shares_on_visibility_change(db, entity_type, obj, new_visibility, lab_id, actor_id=user_id)
    obj.visibility = new_visibility
    obj.lab_id = lab_id
