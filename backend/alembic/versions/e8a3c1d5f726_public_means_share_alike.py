"""public means share-alike: license the records that are already public, drop the per-user choice

Revision ID: e8a3c1d5f726
Revises: d7e2b9c4a615
"""
import sqlalchemy as sa
from alembic import op

revision = "e8a3c1d5f726"
down_revision = "d7e2b9c4a615"
branch_labels = None
depends_on = None

CODE = "cc-by-sa-4.0"
TABLES = (("hypothesis", "hypotheses"), ("observation", "observations"), ("prediction", "predictions"),
          ("worldview", "worldview"), ("question", "questions"), ("task", "research_tasks"))


def backfill(bind) -> None:
    """Живые публичные записи без выданных условий получают CC BY-SA 4.0 от автора. Повторный вызов ничего не меняет."""
    for etype, table in TABLES:
        bind.execute(sa.text(
            f"INSERT INTO record_licenses (entity_type, entity_id, code, granted_by) "
            f"SELECT CAST(:etype AS VARCHAR), t.id, CAST(:code AS VARCHAR), t.user_id FROM {table} t "
            f"WHERE t.visibility = 'public' AND t.deleted_at IS NULL "
            f"AND NOT EXISTS (SELECT 1 FROM record_licenses l WHERE l.entity_type = CAST(:etype AS VARCHAR) AND l.entity_id = t.id)"),
            {"etype": etype, "code": CODE})


def upgrade() -> None:
    backfill(op.get_bind())
    op.drop_column("users", "default_terms")


def downgrade() -> None:
    op.add_column("users", sa.Column("default_terms", sa.String(32), nullable=True))
