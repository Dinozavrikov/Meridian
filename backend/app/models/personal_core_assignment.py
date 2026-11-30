from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String, Integer, DateTime, ForeignKey, Index, UniqueConstraint, func
from datetime import datetime

from app.db.base import Base


class PersonalCoreAssignment(Base):
    __tablename__ = "personal_core_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("user_id", "entity_type", "entity_id", name="uq_personal_core_assignment"),
        Index("ix_personal_core_assignments_entity", "entity_type", "entity_id"),  # очистка при удалении записи
    )
