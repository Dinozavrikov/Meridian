"""Состояние закрепления снимков для страниц: none (ждет ночного прогона), pending (отправлено, ждем блок), confirmed."""
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.checkpoints import CheckpointAnchor, CheckpointAnchorLeaf


async def anchor_states(db: AsyncSession, checkpoint_ids: Iterable[int]) -> dict[int, dict]:
    """{id снимка: {state, at, btc_height}}. at: время подтверждения в Биткоине, а пока ждем, время отправки."""
    ids = sorted(set(checkpoint_ids))
    out = {i: {"state": "none", "at": None, "btc_height": None} for i in ids}
    if not ids:
        return out
    rows = (await db.execute(
        select(CheckpointAnchorLeaf.checkpoint_id, CheckpointAnchor.created_at,
               CheckpointAnchor.confirmed_at, CheckpointAnchor.btc_height)
        .join(CheckpointAnchor, CheckpointAnchor.id == CheckpointAnchorLeaf.anchor_id)
        .where(CheckpointAnchorLeaf.checkpoint_id.in_(ids))
    )).all()
    for cid, created, confirmed, height in rows:
        out[cid] = {"state": "confirmed" if confirmed is not None else "pending",
                    "at": (confirmed or created).isoformat(), "btc_height": height}
    return out
