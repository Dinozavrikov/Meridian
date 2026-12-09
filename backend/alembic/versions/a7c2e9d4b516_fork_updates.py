"""notifications about updates of the original of a branch: content hash, seen marker, dismissed sources, email pref

Revision ID: a7c2e9d4b516
Revises: f1b6d4a8c293
"""
from alembic import op
import sqlalchemy as sa

revision = "a7c2e9d4b516"
down_revision = "f1b6d4a8c293"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notification_prefs", sa.Column("fork_updates", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("fork_items", sa.Column("source_content_hash", sa.String(length=64), nullable=True))
    op.add_column("fork_items", sa.Column("seen_source_hash", sa.String(length=64), nullable=True))
    op.add_column("forks", sa.Column("notified_signature", sa.String(length=64), nullable=True))
    op.create_table(
        "fork_dismissed_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fork_id", sa.Integer(), sa.ForeignKey("forks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("fork_id", "source_type", "source_id", name="uq_fork_dismissed_source"),
    )
    op.create_index("ix_fork_dismissed_sources_fork_id", "fork_dismissed_sources", ["fork_id"])


def downgrade() -> None:
    op.drop_index("ix_fork_dismissed_sources_fork_id", table_name="fork_dismissed_sources")
    op.drop_table("fork_dismissed_sources")
    op.drop_column("forks", "notified_signature")
    op.drop_column("fork_items", "seen_source_hash")
    op.drop_column("fork_items", "source_content_hash")
    op.drop_column("notification_prefs", "fork_updates")
