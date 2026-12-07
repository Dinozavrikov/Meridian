"""Graph walking for forks.

Finds the records directly connected to a record, builds the manifest of what a
fork will copy (the record, its direct neighbours, and any far records the user
picked together with the path back to the root), and enforces access and size
limits. Every record is checked again here, never trusted from the client.
"""

from __future__ import annotations

import os
from collections import deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_registry import ENTITY_MODELS
from app.models.entities import EntityHypothesis, Link, TaskScale, TaskScaleHypothesis
from app.services.fork_copy import TITLE_FIELD, ForkSourceDenied, load_forkable

# Upper bounds, set per deployment like the snapshot limits.
FORK_MAX_ITEMS = int(os.environ.get("FORK_MAX_ITEMS", "300"))
# с чего можно начинать ветку: остальные типы входят в нее только как окружение гипотезы или убеждения
FORK_ROOT_TYPES = frozenset({"hypothesis", "worldview"})
FORK_MAX_GRAPH_NODES = int(os.environ.get("FORK_MAX_GRAPH_NODES", "2000"))

Node = tuple[str, int]


class ForkTooLarge(Exception):
    def __init__(self, count: int, limit: int) -> None:
        super().__init__(f"{count} records exceed the limit of {limit}")
        self.count = count
        self.limit = limit


class ForkUnreachable(Exception):
    """A requested record is not connected to the root through records the user may fork."""

    def __init__(self, node: Node) -> None:
        super().__init__(f"{node[0]} {node[1]} is not reachable")
        self.node = node


async def _require(db: AsyncSession, user, node: Node):
    row = await load_forkable(db, user.id, node[0], node[1])
    if row is None:
        raise ForkSourceDenied(node[0], node[1])
    return row


async def _candidates(db: AsyncSession, node: Node, row) -> set[Node]:
    """Records tied to `node` by links, evidence, predictions or task scales."""
    etype, eid = node
    owner = row.user_id
    found: set[Node] = set()

    async def add(stmt, kind=None):
        for r in (await db.execute(stmt)).all():
            found.add((kind, r[0]) if kind else (r[0], r[1]))

    # Only links drawn by the record's owner are followed.
    await add(select(Link.to_type, Link.to_id).where(
        Link.user_id == owner, Link.from_type == etype, Link.from_id == eid))
    await add(select(Link.from_type, Link.from_id).where(
        Link.user_id == owner, Link.to_type == etype, Link.to_id == eid))
    await add(select(EntityHypothesis.hypothesis_id).where(
        EntityHypothesis.parent_type == etype, EntityHypothesis.parent_id == eid), "hypothesis")
    if etype == "hypothesis":
        await add(select(EntityHypothesis.parent_type, EntityHypothesis.parent_id).where(
            EntityHypothesis.hypothesis_id == eid))
        pred = ENTITY_MODELS["prediction"]
        await add(select(pred.id).where(pred.hypothesis_id == eid, pred.deleted_at.is_(None)), "prediction")
        await add(select(TaskScale.task_id).join(
            TaskScaleHypothesis, TaskScaleHypothesis.task_scale_id == TaskScale.id
        ).where(TaskScaleHypothesis.hypothesis_id == eid), "task")
    if etype == "prediction" and row.hypothesis_id is not None:
        found.add(("hypothesis", row.hypothesis_id))
    if etype == "task":
        await add(select(TaskScaleHypothesis.hypothesis_id).join(
            TaskScale, TaskScale.id == TaskScaleHypothesis.task_scale_id
        ).where(TaskScale.task_id == eid), "hypothesis")
    return {n for n in found if n[0] in ENTITY_MODELS and n != node}


async def neighbors(db: AsyncSession, user, node: Node, lab_id: int | None = None) -> list[Node]:
    """Direct neighbours of `node` that `user` may fork, in a stable order."""
    row = await load_forkable(db, user.id, node[0], node[1])
    if row is None:
        return []
    out: list[Node] = []
    for etype, eid in sorted(await _candidates(db, node, row)):
        cand = await load_forkable(db, user.id, etype, eid)
        if cand is not None and (lab_id is None or cand.lab_id == lab_id):
            out.append((etype, eid))
    return out


async def _bfs(db, user, root: Node, targets: set[Node], node_cap: int, everything: bool = False,
               lab_id: int | None = None):
    dist = {root: 0}
    parent: dict[Node, Node] = {}
    queue = deque([root])
    remaining = set(targets) - {root}
    first = True
    while queue:
        if not everything and not remaining and not first:
            break
        cur = queue.popleft()
        first = False
        for n in await neighbors(db, user, cur, lab_id):
            if n not in dist:
                dist[n] = dist[cur] + 1
                parent[n] = cur
                queue.append(n)
                remaining.discard(n)
        if len(dist) > node_cap:
            raise ForkTooLarge(len(dist), node_cap)
    return dist, parent


async def build_manifest(db: AsyncSession, user, root, extra=(), max_items: int | None = None,
                         everything: bool = False, lab_id: int | None = None) -> dict:
    """The records a fork copies: root, its direct neighbours, and picked far records with paths.
    With `everything`, all records reachable from the root."""
    root = (root[0], int(root[1]))
    wanted = [(t, int(i)) for t, i in extra]
    await _require(db, user, root)
    dist, parent = await _bfs(db, user, root, set(wanted), FORK_MAX_GRAPH_NODES, everything, lab_id)
    chosen = set(dist) if everything else {root} | {n for n, d in dist.items() if d == 1}
    for target in wanted:
        if target not in dist:
            raise ForkUnreachable(target)
        n = target
        while n != root:
            chosen.add(n)
            n = parent[n]
    items = sorted(chosen, key=lambda n: (dist[n], n))
    limit = max_items or FORK_MAX_ITEMS
    if len(items) > limit:
        raise ForkTooLarge(len(items), limit)
    return {
        "root": {"type": root[0], "id": root[1]},
        "items": [{"type": t, "id": i, "level": dist[(t, i)]} for t, i in items],
    }


def manifest_sources(manifest: dict) -> list[Node]:
    return [(i["type"], i["id"]) for i in manifest["items"]]


async def preview_neighbors(db: AsyncSession, user, node: Node, lab_id: int | None = None) -> list[dict]:
    """Next level for the picker: neighbours of `node` with their titles."""
    await _require(db, user, node)
    out = []
    for etype, eid in await neighbors(db, user, node, lab_id):
        row = await load_forkable(db, user.id, etype, eid)
        out.append({"type": etype, "id": eid, "title": getattr(row, TITLE_FIELD[etype])})
    return out
