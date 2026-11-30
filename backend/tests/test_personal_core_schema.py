"""Схема назначений: имена в модели совпадают с базой из миграций, у очистки по записи есть индекс."""
import pytest
from sqlalchemy import UniqueConstraint, text

from app.db.session import AsyncSessionLocal
from app.models.personal_core_assignment import PersonalCoreAssignment


async def _db_indexes():
    async with AsyncSessionLocal() as db:
        rows = await db.execute(text(
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'personal_core_assignments'"))
        return {name: definition for name, definition in rows.all() if not name.endswith("_pkey")}


@pytest.mark.asyncio
async def test_model_names_match_migrated_database():
    table = PersonalCoreAssignment.__table__
    declared = {c.name for c in table.constraints if isinstance(c, UniqueConstraint)} | {i.name for i in table.indexes}
    assert declared == set(await _db_indexes())


@pytest.mark.asyncio
async def test_cleanup_by_record_has_an_index():
    assert any("(entity_type, entity_id)" in d for d in (await _db_indexes()).values())
