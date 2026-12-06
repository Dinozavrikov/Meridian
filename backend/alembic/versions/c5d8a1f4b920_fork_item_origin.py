"""fork item: first author and inherited verification

Revision ID: c5d8a1f4b920
Revises: b3e91f0c6a52
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c5d8a1f4b920"
down_revision = "b3e91f0c6a52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("fork_items", sa.Column("origin_author_id", sa.Integer(), nullable=True))
    op.add_column("fork_items", sa.Column("inherited", JSONB(), nullable=True))
    op.create_foreign_key("fork_items_origin_author_id_fkey", "fork_items", "users",
                          ["origin_author_id"], ["id"], ondelete="SET NULL")
    op.execute("UPDATE fork_items SET origin_author_id = source_author_id")


def downgrade() -> None:
    op.drop_constraint("fork_items_origin_author_id_fkey", "fork_items", type_="foreignkey")
    op.drop_column("fork_items", "inherited")
    op.drop_column("fork_items", "origin_author_id")
