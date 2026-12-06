"""add forks and fork_items (состояние ветвления и происхождение копий)

Revision ID: a7c41d2e9b30
Revises: 6e2322ff4e49
Create Date: 2026-12-02 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "a7c41d2e9b30"
down_revision = "6e2322ff4e49"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_token", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("root_type", sa.String(length=32), nullable=True),
        sa.Column("root_id", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False, server_default=sa.text("'copying'")),
        sa.Column("manifest", postgresql.JSONB(), nullable=True),
        sa.Column("total_items", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("done_items", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("skipped_items", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("user_id", "idempotency_token", name="uq_forks_user_token"),
    )
    op.create_index("ix_forks_user_id", "forks", ["user_id"])
    op.create_index("idx_forks_state_heartbeat", "forks", ["state", "heartbeat_at"])
    op.create_table(
        "fork_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fork_id", sa.Integer(), sa.ForeignKey("forks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_object_key", sa.String(length=255), nullable=True),
        sa.Column("source_commit_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("fork_id", "source_type", "source_id", name="uq_fork_items_source"),
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_fork_items_copy"),
    )
    op.create_index("ix_fork_items_fork_id", "fork_items", ["fork_id"])


def downgrade() -> None:
    op.drop_table("fork_items")
    op.drop_table("forks")
