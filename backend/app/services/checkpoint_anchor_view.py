"""Внешний якорь снимков для страниц и API: состояние (none, pending, confirmed) и доказательство включения."""
import base64
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.checkpoints import CheckpointAnchor, CheckpointAnchorLeaf, LabCheckpoint
from app.services import anchor_merkle

PROOF_FORMAT = "meridian.anchor-proof.v1"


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


async def build_anchor_proof(db: AsyncSession, checkpoint: LabCheckpoint) -> dict | None:
    """Все, что нужно специалисту для проверки: лист, путь по дереву до корня, корень и метка OpenTimestamps.
    None, если снимок еще не вошел ни в одну пачку. Перед ответом дерево пересчитывается и сверяется с записанным корнем:
    если листья расходятся с корнем, это ошибка сервера, а не молчаливо неверное доказательство."""
    mine = (await db.execute(
        select(CheckpointAnchorLeaf).where(CheckpointAnchorLeaf.checkpoint_id == checkpoint.id)
    )).scalar_one_or_none()
    if mine is None:
        return None
    anchor = await db.get(CheckpointAnchor, mine.anchor_id)
    hashes = (await db.execute(
        select(CheckpointAnchorLeaf.commit_hash).where(CheckpointAnchorLeaf.anchor_id == anchor.id)
        .order_by(CheckpointAnchorLeaf.position)
    )).scalars().all()
    data = [anchor_merkle.leaf_data(h) for h in hashes]
    if anchor_merkle.root(data).hex() != anchor.root_hash:
        raise RuntimeError(f"anchor {anchor.id}: the stored leaves no longer give the anchored root")
    return {
        "format": PROOF_FORMAT,
        "commit_hash": mine.commit_hash,
        "leaf_data": data[mine.position].hex(),
        "merkle_path": [{"side": side, "hash": h.hex()} for side, h in anchor_merkle.path(data, mine.position)],
        "root": anchor.root_hash,
        "state": "confirmed" if anchor.confirmed_at is not None else "pending",
        "btc_height": anchor.btc_height,
        "ots": base64.b64encode(anchor.proof).decode("ascii"),
    }
