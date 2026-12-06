"""entity_comments.removed_at: заглушка вместо убранной архивной копии комментария

Revision ID: b3e91f0c6a52
Revises: a7c41d2e9b30
"""
from alembic import op
import sqlalchemy as sa

revision = "b3e91f0c6a52"
down_revision = "a7c41d2e9b30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("entity_comments", sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("entity_comments", "removed_at")
