"""Внешний якорь снимков: раз в сутки все снимки без якоря собираются в дерево Меркла, корень уходит в календари
OpenTimestamps, метка сохраняется; раз в несколько часов ожидающие метки дозревают до записи в блок Биткоина.
Наружу уходит только непрозрачный хеш корня. Проект: backend/docs/LAB_CHECKPOINTS.md."""
import asyncio
import logging

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from app.db.session import AsyncSessionLocal
from app.models.checkpoints import CheckpointAnchor, CheckpointAnchorLeaf, LabCheckpoint
from app.services import anchor_merkle, anchor_ots

log = logging.getLogger(__name__)


async def run_anchor_round() -> int | None:
    """Закрепляет снимки, у которых еще нет якоря. Возвращает id новой пачки или None (нечего закреплять, календари
    молчат, другой процесс успел раньше): ничего не сохраняется, повторится в следующий запуск."""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(LabCheckpoint.id, LabCheckpoint.commit_hash)
            .where(~exists().where(CheckpointAnchorLeaf.checkpoint_id == LabCheckpoint.id))
            .order_by(LabCheckpoint.id)
        )).all()
        if not rows:
            return None
        root = anchor_merkle.root([anchor_merkle.leaf_data(h) for _, h in rows])
        try:
            proof = await asyncio.to_thread(anchor_ots.submit, root)  # сеть: не держим цикл событий
        except anchor_ots.AnchorUnavailable:
            log.warning("anchor: no calendar answered, %s snapshots wait for the next round", len(rows))
            return None
        anchor = CheckpointAnchor(root_hash=root.hex(), leaf_count=len(rows), proof=proof)
        db.add(anchor)
        await db.flush()
        db.add_all([
            CheckpointAnchorLeaf(anchor_id=anchor.id, position=i, checkpoint_id=cid, commit_hash=h)
            for i, (cid, h) in enumerate(rows)
        ])
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()  # те же снимки успел закрепить другой процесс
            log.info("anchor: the snapshots were anchored by another process meanwhile")
            return None
        return anchor.id


async def run_anchor_upgrade() -> int:
    """Спрашивает календари про ожидающие метки; возвращает число меток, дозревших до блока Биткоина."""
    confirmed = 0
    async with AsyncSessionLocal() as db:
        anchors = (await db.execute(
            select(CheckpointAnchor).where(CheckpointAnchor.btc_height.is_(None)).order_by(CheckpointAnchor.id)
        )).scalars().all()
        for anchor in anchors:
            try:
                proof, height = await asyncio.to_thread(anchor_ots.upgrade, anchor.proof)
            except Exception:
                log.exception("anchor %s: upgrade failed", anchor.id)
                continue
            if height is None:
                continue  # в блок еще не попало
            anchor.proof, anchor.btc_height, anchor.confirmed_at = proof, height, func.now()
            confirmed += 1
        await db.commit()
    return confirmed
