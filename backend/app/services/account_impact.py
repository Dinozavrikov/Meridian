"""What deleting an account does to the person's own content and to branches other people made from it. The numbers
feed the warning on the deletion screen; nothing is written here."""
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_registry import ENTITY_MODELS
from app.models.fork import Fork, ForkItem
from app.models.social import EntityComment, Lab
from app.services.fork_comments import archived_ids_stmt


async def deletion_impact(db: AsyncSession, user_id: int) -> dict:
    public = 0
    for model in ENTITY_MODELS.values():
        stmt = select(func.count()).select_from(model).where(model.user_id == user_id, model.visibility == "public")
        if hasattr(model, "deleted_at"):
            stmt = stmt.where(model.deleted_at.is_(None))
        public += (await db.execute(stmt)).scalar_one()
    labs = (await db.execute(select(func.count()).select_from(Lab).where(Lab.owner_id == user_id))).scalar_one()
    # Ветки других людей, в происхождении которых стоит этот человек: они останутся у владельцев, а имя исчезнет.
    branches = (await db.execute(
        select(func.count(func.distinct(Fork.id))).select_from(Fork).join(ForkItem, ForkItem.fork_id == Fork.id).where(
            or_(ForkItem.source_author_id == user_id, ForkItem.origin_author_id == user_id),
            Fork.user_id != user_id, Fork.state != "deleted", ForkItem.entity_type != "comment")
    )).scalar_one()
    archived = (await db.execute(select(func.count()).select_from(EntityComment).where(
        EntityComment.author_id == user_id, EntityComment.id.in_(archived_ids_stmt())))).scalar_one()
    return {"public_records": public, "own_labs": labs, "branches_by_others": branches, "archived_comments": archived}
