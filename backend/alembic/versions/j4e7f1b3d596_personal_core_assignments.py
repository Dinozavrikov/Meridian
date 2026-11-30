"""personal core assignments

Revision ID: j4e7f1b3d596
Revises: i3d6f0a2c485
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "j4e7f1b3d596"
down_revision = "i3d6f0a2c485"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "personal_core_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "entity_type", "entity_id", name="uq_personal_core_assignment"),
    )
    op.create_index("ix_personal_core_assignments_entity", "personal_core_assignments", ["entity_type", "entity_id"])


def downgrade():
    op.drop_table("personal_core_assignments")
