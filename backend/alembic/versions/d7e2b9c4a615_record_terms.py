"""record terms: default choice, grant history, terms of a fork source

Revision ID: d7e2b9c4a615
Revises: c5d8a1f4b920
"""
import sqlalchemy as sa
from alembic import op

revision = "d7e2b9c4a615"
down_revision = "c5d8a1f4b920"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("default_terms", sa.String(32), nullable=True))
    op.add_column("fork_items", sa.Column("source_terms", sa.String(32), nullable=True))
    op.create_table(
        "record_licenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("granted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("idx_record_licenses_entity", "record_licenses", ["entity_type", "entity_id"])


def downgrade() -> None:
    op.drop_table("record_licenses")
    op.drop_column("fork_items", "source_terms")
    op.drop_column("users", "default_terms")
