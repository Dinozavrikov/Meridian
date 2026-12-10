"""external anchor of snapshots: Merkle batches stamped with OpenTimestamps

Revision ID: c5e8a1d7f392
Revises: a7c2e9d4b516
"""
from alembic import op
import sqlalchemy as sa

revision = "c5e8a1d7f392"
down_revision = "a7c2e9d4b516"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "checkpoint_anchors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("root_hash", sa.String(length=64), nullable=False),
        sa.Column("leaf_count", sa.Integer(), nullable=False),
        sa.Column("proof", sa.LargeBinary(), nullable=False),
        sa.Column("btc_height", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "checkpoint_anchor_leaves",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("anchor_id", sa.Integer(), sa.ForeignKey("checkpoint_anchors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("checkpoint_id", sa.Integer(), sa.ForeignKey("lab_checkpoints.id", ondelete="SET NULL"), nullable=True),
        sa.Column("commit_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("anchor_id", "position", name="uq_checkpoint_anchor_leaf_position"),
    )
    op.create_index("ix_checkpoint_anchor_leaves_anchor_id", "checkpoint_anchor_leaves", ["anchor_id"])
    op.create_index("uq_checkpoint_anchor_leaf_checkpoint", "checkpoint_anchor_leaves", ["checkpoint_id"], unique=True,
                    postgresql_where=sa.text("checkpoint_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_checkpoint_anchor_leaf_checkpoint", table_name="checkpoint_anchor_leaves")
    op.drop_index("ix_checkpoint_anchor_leaves_anchor_id", table_name="checkpoint_anchor_leaves")
    op.drop_table("checkpoint_anchor_leaves")
    op.drop_table("checkpoint_anchors")
