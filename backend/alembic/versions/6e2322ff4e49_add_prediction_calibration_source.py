"""add prediction calibration_source (маркер копии прогноза при fork)

Revision ID: 6e2322ff4e49
Revises: j4e7f1b3d596
Create Date: 2026-12-02 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "6e2322ff4e49"
down_revision = "j4e7f1b3d596"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("predictions", sa.Column("calibration_source", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("predictions", "calibration_source")
