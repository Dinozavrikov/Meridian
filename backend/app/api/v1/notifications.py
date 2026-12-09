"""Центр уведомлений: общий счетчик и списки по видам. Проект: backend/docs/NOTIFICATIONS.md."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services.notifications import collect, collect_counts

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/count")
async def notifications_count(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Дешевый счет для опроса: {"total": N, "kinds": {вид: число}}; виды без пунктов не перечисляются."""
    return await collect_counts(db, user)


@router.get("")
async def notifications_list(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Группы по видам: не больше 20 пунктов на вид, число в группе точное."""
    return {"groups": await collect(db, user)}
