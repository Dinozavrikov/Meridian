"""fork_items.source_row_hash: content hash of the source at fork time

Revision ID: f1b6d4a8c293
Revises: e8a3c1d5f726
"""
from alembic import op
import sqlalchemy as sa

revision = "f1b6d4a8c293"
down_revision = "e8a3c1d5f726"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("fork_items", sa.Column("source_row_hash", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("fork_items", "source_row_hash")
