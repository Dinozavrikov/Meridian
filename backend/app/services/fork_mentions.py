"""Links inside copied texts. A mention of a record that was copied in the same fork must lead to the copy, not
back to the original; a mention of anything else keeps pointing where it did. Comments are left word for word: an
archived copy of someone else's words is not edited."""
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_registry import ENTITY_MODELS
from app.core.text_fields import RICH_TEXT_FIELDS
from app.models.entities import Result
from app.models.fork import Fork, ForkItem

_HREF = re.compile(r"""(href\s*=\s*["'])meridian://([a-z]+)/([0-9]{1,10})(?=["'])""")
_MODELS = {**ENTITY_MODELS, "result": Result}


def remap_html(html: str | None, idmap: dict[tuple[str, int], int]) -> str | None:
    """Rewrite the href of every mention whose target was copied; plain text that merely looks like a link stays."""
    if not html or "meridian://" not in html:
        return html

    def swap(m: re.Match) -> str:
        new = idmap.get((m.group(2), int(m.group(3))))
        return m.group(0) if new is None else f"{m.group(1)}meridian://{m.group(2)}/{new}"

    return _HREF.sub(swap, html)


async def remap_copied_mentions(db: AsyncSession, fork: Fork) -> int:
    """Point the links in the rich texts of this fork's copies at the copies. Returns how many fields changed.
    The old-to-new map is the fork's own `fork_items`; the mention listener re-syncs `entity_mentions` on flush."""
    items = (await db.execute(select(ForkItem).where(
        ForkItem.fork_id == fork.id, ForkItem.entity_type.in_(list(_MODELS))))).scalars().all()
    idmap = {(i.source_type, i.source_id): i.entity_id for i in items}
    changed = 0
    for item in items:
        model = _MODELS[item.entity_type]
        row = await db.get(model, item.entity_id)
        if row is None:
            continue
        for field in RICH_TEXT_FIELDS.get(model.__name__, ()):  # у типов без упоминаний (задача) поля нет
            old = getattr(row, field)
            new = remap_html(old, idmap)
            if new != old:
                setattr(row, field, new)
                changed += 1
    await db.flush()
    return changed
