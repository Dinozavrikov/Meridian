from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import ConfigDict, Field
from sqlalchemy import select, delete, or_, and_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_current_user_optional
from app.core.lab_access import entity_visibility_filter, get_entity_for_view, links_alive
from app.db.session import get_db
from app.models.entities import Link, EntityHypothesis
from app.models.personal_core_assignment import PersonalCoreAssignment
from app.models.user import User
from app.core.entity_registry import ENTITY_MODELS
from app.schemas._strict import StrictIn

router = APIRouter(prefix="/personal-cores", tags=["personal-cores"])


MAX_ID = 2_147_483_647  # предел INTEGER в PostgreSQL
EntityId = Annotated[int, Path(gt=0, le=MAX_ID)]


class AssignIn(StrictIn):
    model_config = ConfigDict(extra="forbid")

    entity_type: str
    entity_id: int = Field(gt=0, le=MAX_ID)


@router.post("")
async def assign_personal_core(body: AssignIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    model = ENTITY_MODELS.get(body.entity_type)
    if not model:
        raise HTTPException(400, "Неизвестный тип сущности")
    await get_entity_for_view(db, model, body.entity_id, user.id)  # нет доступа или записи: бросает исключение
    stmt = (
        pg_insert(PersonalCoreAssignment)
        .values(user_id=user.id, entity_type=body.entity_type, entity_id=body.entity_id)
        .on_conflict_do_nothing(index_elements=["user_id", "entity_type", "entity_id"])
        .returning(PersonalCoreAssignment.id)
    )
    created = (await db.execute(stmt)).scalar_one_or_none() is not None
    await db.commit()
    return {"ok": True, "created": created}


@router.delete("/{entity_type}/{entity_id}")
async def unassign_personal_core(entity_type: str, entity_id: EntityId, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if entity_type not in ENTITY_MODELS:
        raise HTTPException(400, "Неизвестный тип сущности")
    # Доступ к записи не проверяется намеренно: свою настройку можно убрать, даже если запись
    # стала недоступной. Удаляется только строка этого пользователя, ответ не зависит от записи.
    await db.execute(delete(PersonalCoreAssignment).where(
        PersonalCoreAssignment.user_id == user.id,
        PersonalCoreAssignment.entity_type == entity_type,
        PersonalCoreAssignment.entity_id == entity_id,
    ))
    await db.commit()
    return {"ok": True}


async def _has_visible_neighbor(db: AsyncSession, entity_type: str, entity_id: int, user_id: int) -> bool:
    """Есть ли связь с записью, которую этот пользователь видит (та же видимость, что в ленте): «висящая»
    связь к чужой приватной или удаленной записи не делает назначение активным, карточка по ней не построится.
    Не больше запроса на тип соседних записей, а не на каждую связь."""
    neighbors: dict[str, set[int]] = defaultdict(set)
    links = await db.execute(select(Link.from_type, Link.from_id, Link.to_type, Link.to_id).where(
        or_(and_(Link.from_type == entity_type, Link.from_id == entity_id),
            and_(Link.to_type == entity_type, Link.to_id == entity_id)),
        links_alive(),
    ))
    for from_type, from_id, to_type, to_id in links.all():
        if (from_type, from_id) == (entity_type, entity_id):
            neighbors[to_type].add(to_id)
        else:
            neighbors[from_type].add(from_id)
    own_side = (
        EntityHypothesis.hypothesis_id == entity_id if entity_type == "hypothesis"
        else and_(EntityHypothesis.parent_type == entity_type, EntityHypothesis.parent_id == entity_id)
    )
    competing = await db.execute(select(
        EntityHypothesis.parent_type, EntityHypothesis.parent_id, EntityHypothesis.hypothesis_id).where(own_side))
    for parent_type, parent_id, hypothesis_id in competing.all():
        if entity_type == "hypothesis":
            neighbors[parent_type].add(parent_id)
        else:
            neighbors["hypothesis"].add(hypothesis_id)
    for ntype, ids in neighbors.items():
        model = ENTITY_MODELS.get(ntype)
        if model is None:
            continue
        found = await db.scalar(
            select(model.id).where(model.id.in_(ids), entity_visibility_filter(model, user_id)).limit(1))
        if found is not None:
            return True
    return False


@router.get("/{entity_type}/{entity_id}")
async def personal_core_state(entity_type: str, entity_id: EntityId, user=Depends(get_current_user_optional), db: AsyncSession = Depends(get_db)):
    if not user:
        return {"is_personal_core": False, "is_personal_core_pending": False}
    model = ENTITY_MODELS.get(entity_type)
    if not model:
        raise HTTPException(400, "Неизвестный тип сущности")
    await get_entity_for_view(db, model, entity_id, user.id)  # нет доступа или записи: бросает исключение
    assigned = await db.scalar(select(PersonalCoreAssignment).where(
        PersonalCoreAssignment.user_id == user.id,
        PersonalCoreAssignment.entity_type == entity_type,
        PersonalCoreAssignment.entity_id == entity_id,
    )) is not None
    # Ждать связей может только назначенная запись: без назначения соседи на ответ не влияют.
    pending = assigned and not await _has_visible_neighbor(db, entity_type, entity_id, user.id)
    return {"is_personal_core": assigned, "is_personal_core_pending": pending}
