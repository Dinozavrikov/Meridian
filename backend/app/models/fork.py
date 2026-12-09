"""Ветвление (fork): состояние копирования и происхождение копий. См. backend/docs/FORKING.md."""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Состояния ветки: единый источник для кода. Первое — начальное.
FORK_STATES = ("copying", "ready", "failed", "cancelled", "deleted")


class Fork(Base):
    """Одна операция ветвления: состояние, манифест (что копируем), прогресс и пульс воркера.
    Операционное состояние, не содержимое: в снимки лабы не входит."""
    __tablename__ = "forks"
    id:                Mapped[int]        = mapped_column(primary_key=True)
    user_id:           Mapped[int]        = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    idempotency_token: Mapped[str]        = mapped_column(String(64))
    source_type:       Mapped[str]        = mapped_column(String(32))
    source_id:         Mapped[int]        = mapped_column(Integer)
    # root_* — копия, получившаяся из source_*; заполняется, когда ветка готова
    root_type:         Mapped[str | None] = mapped_column(String(32), nullable=True)
    root_id:           Mapped[int | None] = mapped_column(Integer, nullable=True)
    state:             Mapped[str]        = mapped_column(String(16), default=FORK_STATES[0], server_default=text("'copying'"))
    manifest:          Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    total_items:       Mapped[int]        = mapped_column(Integer, default=0, server_default=text("0"))
    done_items:        Mapped[int]        = mapped_column(Integer, default=0, server_default=text("0"))
    skipped_items:     Mapped[int]        = mapped_column(Integer, default=0, server_default=text("0"))
    total_bytes:       Mapped[int]        = mapped_column(BigInteger, default=0, server_default=text("0"))
    heartbeat_at:      Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at:        Mapped[datetime]   = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    finished_at:       Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error:             Mapped[str | None] = mapped_column(String(500), nullable=True)
    # подпись набора изменений оригинала, о которых уже написали письмом: одно и то же письмо дважды не шлем
    notified_signature: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_token", name="uq_forks_user_token"),
        Index("idx_forks_state_heartbeat", "state", "heartbeat_at"),
    )


class ForkItem(Base):
    """Происхождение одной копии записи. entity_type/entity_id — КОПИЯ (как у полиморфных детей,
    чистится при удалении копии через POLYMORPHIC_CHILD_MODELS); остальное — источник. Автор источника
    обнуляется при удалении пользователя (обезличивание), id источника без FK: оригинал может исчезнуть."""
    __tablename__ = "fork_items"
    id:                 Mapped[int]        = mapped_column(primary_key=True)
    fork_id:            Mapped[int]        = mapped_column(ForeignKey("forks.id", ondelete="CASCADE"), index=True)
    entity_type:        Mapped[str]        = mapped_column(String(32))
    entity_id:          Mapped[int]        = mapped_column(Integer)
    source_type:        Mapped[str]        = mapped_column(String(32))
    source_id:          Mapped[int]        = mapped_column(Integer)
    source_author_id:   Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # первый автор по всей цепочке копий; source_author_id — только тот, у кого взято
    origin_author_id:   Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # не NULL: проверка чужая (унаследованный уровень, история, источники), см. services/fork_origin.py
    inherited:          Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    # условия, перешедшие от источника: копия несет ровно их; NULL — условий не было
    source_terms:       Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_object_key:  Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_commit_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # хеш содержимого источника в момент ветвления: точка отсчета для будущих уведомлений и слияния
    source_row_hash:    Mapped[str | None] = mapped_column(String(64), nullable=True)
    # хеш только полей содержимого (services/fork_content.py): расчетные столбцы источника его не меняют; у старых веток NULL
    source_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # версия источника, по которой человек уже принял решение (оставил свою): повторно о ней не напоминаем
    seen_source_hash:   Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at:         Mapped[datetime]   = mapped_column(DateTime(timezone=True), server_default=text("now()"))

    __table_args__ = (
        UniqueConstraint("fork_id", "source_type", "source_id", name="uq_fork_items_source"),
        UniqueConstraint("entity_type", "entity_id", name="uq_fork_items_copy"),
    )


class RecordLicense(Base):
    """Выдача условий на запись. Только добавляется: действующая — последняя, прежние остаются в истории."""
    __tablename__ = "record_licenses"
    id:          Mapped[int]        = mapped_column(primary_key=True)
    entity_type: Mapped[str]        = mapped_column(String(32))
    entity_id:   Mapped[int]        = mapped_column(Integer)
    code:        Mapped[str]        = mapped_column(String(32))
    granted_by:  Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    granted_at:  Mapped[datetime]   = mapped_column(DateTime(timezone=True), server_default=text("now()"))

    __table_args__ = (Index("idx_record_licenses_entity", "entity_type", "entity_id"),)


class ForkDismissedSource(Base):
    """Запись оригинала, о которой человек решил «не нужна»: в обновлениях ветки она больше не показывается."""
    __tablename__ = "fork_dismissed_sources"
    id:          Mapped[int]      = mapped_column(primary_key=True)
    fork_id:     Mapped[int]      = mapped_column(ForeignKey("forks.id", ondelete="CASCADE"), index=True)
    source_type: Mapped[str]      = mapped_column(String(32))
    source_id:   Mapped[int]      = mapped_column(Integer)
    created_at:  Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))

    __table_args__ = (UniqueConstraint("fork_id", "source_type", "source_id", name="uq_fork_dismissed_source"),)
