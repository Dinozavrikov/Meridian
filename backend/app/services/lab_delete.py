"""Erasing a laboratory with the traces that have no foreign key. One implementation for the API and for
deleting a fork branch, so the two cannot drift apart."""
from sqlalchemy import select


async def erase_lab(db, lab) -> None:
    """Delete the lab in the transaction of the caller; the caller commits."""
    lab_id = lab.id
    # entity.lab_id -> NULL при удалении лабы идет каскадом на уровне БД
    # (ondelete=SET NULL), в обход resolve_lab_attachment. Без этого шага
    # запись осталась бы с visibility="lab" и lab_id=NULL — нелегальная
    # комбинация (ACCESS_POLICY.md, раздел про ATTACH; см. документ п.22).
    # Публичных записей (visibility="public") это не касается — публичная
    # лаба и так дает entity visibility="public", это не меняется удалением лабы.
    from sqlalchemy import update as sa_update
    from app.models.entities import Observation, Hypothesis, Prediction, EntityHypothesis, Link, Worldview, Question, ResearchTask
    for model in (Observation, Hypothesis, Prediction, Worldview, Question, ResearchTask):
        await db.execute(
            sa_update(model).where(model.lab_id == lab_id, model.visibility == "lab").values(visibility="private")
        )

    # Следы лаборатории без FK: ее стадия (entity_stages, тип "lab"), переводы ее названия и описания и переводы
    # сообщений ее заявок (сами заявки уходят каскадом по FK, а их переводы — нет). Каскад реестра знает только
    # 6 типов записей (backend/docs/EVENT_LOG_AND_CLEANUP.md), эти строки оставались сиротами.
    from sqlalchemy import delete as sa_delete
    from app.models.entities import EntityStage
    from app.models.i18n import ContentTranslation
    from app.models.social import LabJoinRequest
    req_ids = (await db.execute(select(LabJoinRequest.id).where(LabJoinRequest.lab_id == lab_id))).scalars().all()
    await db.execute(sa_delete(EntityStage).where(EntityStage.entity_type == "lab", EntityStage.entity_id == lab_id))
    await db.execute(sa_delete(ContentTranslation).where(ContentTranslation.entity_type == "lab", ContentTranslation.entity_id == lab_id))
    if req_ids:
        await db.execute(sa_delete(ContentTranslation).where(
            ContentTranslation.entity_type == "lab_join_request", ContentTranslation.entity_id.in_(req_ids)))

    from app.models.fork import ForkItem
    await db.execute(sa_delete(ForkItem).where(ForkItem.entity_type == "lab", ForkItem.entity_id == lab_id))
    from app.models.entities import Result
    await db.execute(sa_delete(ForkItem).where(
        ForkItem.entity_type == "result", ForkItem.entity_id.in_(select(Result.id).where(Result.lab_id == lab_id))))
    # переводы результатов без FK: результаты уходят каскадом, а их переводы оставались сиротами
    await db.execute(sa_delete(ContentTranslation).where(
        ContentTranslation.entity_type == "result", ContentTranslation.entity_id.in_(select(Result.id).where(Result.lab_id == lab_id))))
    await db.delete(lab)
