"""Fork of a laboratory: the manifest (the whole lab or a chosen part from its goal) and the copy into a new closed lab.

See backend/docs/FORKING.md. Only records and links are copied: no members, roles, join requests, event log or snapshots.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lab_access import visibility_from_lab
from app.core.slug import unique_slug_for
from app.core.entity_registry import ENTITY_MODELS
from app.models.entities import Link, Result, ResultSourceLink
from app.models.fork import Fork, ForkItem
from app.models.social import Lab, LabMember
from app.models.user import User
from app.services.fork_copy import ForkSourceDenied, _all, clone_row, copy_records, load_forkable
from app.services.fork_graph import FORK_MAX_ITEMS, ForkTooLarge, build_manifest, manifest_sources
from app.services.fork_content import content_hash
from app.services.fork_hash import row_hash
from app.services.fork_origin import parent_item

LAB_TYPE = "lab"
LAB_SCOPES = ("all", "chosen")


class LabForkDenied(Exception):
    """The laboratory does not exist, or is closed and not the user's own."""


class LabGoalMissing(Exception):
    """A chosen part needs the goal of the laboratory as its root, and the user cannot fork it."""


async def load_forkable_lab(db: AsyncSession, user_id: int, lab_id: int):
    """The lab if it is public or the user owns it; otherwise None."""
    lab = await db.get(Lab, lab_id)
    if lab is None:
        return None
    return lab if (lab.is_public or lab.owner_id == user_id) else None


async def _lab_nodes(db: AsyncSession, user, lab: Lab) -> tuple[list[tuple[str, int]], int]:
    """Live records of the lab the user may fork (own or public), and how many others stay behind."""
    nodes: list[tuple[str, int]] = []
    behind = 0
    for etype, model in ENTITY_MODELS.items():
        rows = (await db.execute(
            select(model).where(model.lab_id == lab.id, model.deleted_at.is_(None)).order_by(model.id)
        )).scalars().all()
        for row in rows:
            if row.user_id == user.id or row.visibility == "public":
                nodes.append((etype, row.id))
            else:
                behind += 1
    return nodes, behind


def _result_open_to_outsiders(result, lab) -> bool:
    """What a stranger may read: the same rule as `visible_results_stmt`."""
    return result.visibility == "public" or (lab.is_public and result.is_published and result.visibility == "lab")


async def _lab_results(db: AsyncSession, user, lab: Lab) -> tuple[list[int], int]:
    """Results of the lab the user may copy (own, or readable by a stranger), and how many stay behind."""
    rows = (await db.execute(select(Result).where(Result.lab_id == lab.id).order_by(Result.id))).scalars().all()
    ids = [r.id for r in rows if r.user_id == user.id or _result_open_to_outsiders(r, lab)]
    return ids, len(rows) - len(ids)


async def _copy_results(db: AsyncSession, fork: Fork, user: User, src: Lab, lab: Lab, ids: list[int],
                        idmap: dict, source_docs: dict[int, int]) -> None:
    """Results go into the new lab unpublished; the links and the cited sources follow the copied records."""
    rows = (await db.execute(
        select(Result).where(Result.id.in_(ids), Result.lab_id == src.id).order_by(Result.id)
    )).scalars().all()
    rmap: dict[int, int] = {}
    for r in rows:
        if not (r.user_id == user.id or _result_open_to_outsiders(r, src)):
            continue  # access was lost since the manifest was built
        copy = Result(user_id=user.id, lab_id=lab.id, title=r.title, body=r.body,
                      slug=await unique_slug_for(db, Result, r.title[:60]),
                      visibility=visibility_from_lab(False), is_published=False)
        db.add(copy)
        await db.flush()
        rmap[r.id] = copy.id
        above = await parent_item(db, "result", r.id)
        db.add(ForkItem(
            fork_id=fork.id, entity_type="result", entity_id=copy.id, source_type="result", source_id=r.id,
            source_author_id=r.user_id, origin_author_id=above.origin_author_id if above else r.user_id,
            source_row_hash=row_hash(r), source_content_hash=content_hash(r),
        ))
        for rl in await _all(db, ResultSourceLink, ResultSourceLink.result_id == r.id):
            new_doc = source_docs.get(rl.source_document_id)
            if new_doc is not None:
                db.add(ResultSourceLink(result_id=copy.id, source_document_id=new_doc))
    ends = {**idmap, **{("result", old): new for old, new in rmap.items()}}
    owners = {r.id: r.user_id for r in rows}
    for old, new in rmap.items():
        for link in await _all(db, Link, Link.from_type == "result", Link.from_id == old):
            target = ends.get((link.to_type, link.to_id))
            if target is not None and link.user_id == owners[old]:
                db.add(clone_row(link, user_id=user.id, from_id=new, to_id=target))
        for link in await _all(db, Link, Link.to_type == "result", Link.to_id == old, Link.from_type != "result"):
            source = ends.get((link.from_type, link.from_id))
            model = ENTITY_MODELS.get(link.from_type)
            start = await db.get(model, link.from_id) if model is not None else None
            if source is not None and start is not None and link.user_id == start.user_id:
                db.add(clone_row(link, user_id=user.id, from_id=source, to_id=new))
    await db.flush()


async def build_lab_manifest(db: AsyncSession, user, lab_id: int, *, scope: str = "all", extra=(),
                             everything: bool = False, name: str | None = None,
                             max_items: int | None = None) -> dict:
    """What a lab fork copies. `all`: every record the user may fork, linked or not. `chosen`: the goal of
    the lab and what the picker adds, never leaving the lab."""
    lab = await load_forkable_lab(db, user.id, lab_id)
    if lab is None:
        raise LabForkDenied(lab_id)
    nodes, behind = await _lab_nodes(db, user, lab)
    limit = max_items or FORK_MAX_ITEMS
    if scope == "all":
        if len(nodes) > limit:
            raise ForkTooLarge(len(nodes), limit)
        items = [{"type": t, "id": i, "level": 0} for t, i in nodes]
    else:
        goal = (lab.goal_type, lab.goal_id)
        if lab.goal_id is None or await load_forkable(db, user.id, goal[0], goal[1]) is None:
            raise LabGoalMissing(lab.id)
        items = (await build_manifest(db, user, goal, extra, max_items, everything, lab_id=lab.id))["items"]
    result_ids, results_behind = await _lab_results(db, user, lab)
    return {
        "root": {"type": LAB_TYPE, "id": lab.id},
        "items": items,
        "results": result_ids if scope == "all" else [],
        "lab": {"name": name or lab.name, "scope": scope},
        "closed_by_others": behind + results_behind,
    }


async def copy_lab(db: AsyncSession, fork: Fork, user: User) -> dict[tuple[str, int], int]:
    """Create the new closed lab (the user is its only member, as owner) and copy the manifest into it.
    Runs in the transaction of the fork: a cancelled or failed fork leaves no lab behind."""
    src = await load_forkable_lab(db, user.id, fork.source_id)
    if src is None:
        raise ForkSourceDenied(LAB_TYPE, fork.source_id)
    name = ((fork.manifest or {}).get("lab") or {}).get("name") or src.name
    lab = Lab(owner_id=user.id, name=name, slug=await unique_slug_for(db, Lab, name),
              description=src.description, is_public=False, open_join=False)
    db.add(lab)
    await db.flush()
    db.add(LabMember(lab_id=lab.id, user_id=user.id, role="owner"))
    source_docs: dict[int, int] = {}
    idmap = await copy_records(db, fork, user, manifest_sources(fork.manifest),
                               lab_id=lab.id, visibility=visibility_from_lab(False), source_docs=source_docs)
    if src.goal_id is not None and (src.goal_type, src.goal_id) in idmap:
        lab.goal_type = src.goal_type
        lab.goal_id = idmap[(src.goal_type, src.goal_id)]
    result_ids = list((fork.manifest or {}).get("results") or [])
    if result_ids:
        await _copy_results(db, fork, user, src, lab, result_ids, idmap, source_docs)
    above = await parent_item(db, LAB_TYPE, src.id)
    db.add(ForkItem(
        fork_id=fork.id, entity_type=LAB_TYPE, entity_id=lab.id,
        source_type=LAB_TYPE, source_id=src.id, source_author_id=src.owner_id,
        origin_author_id=above.origin_author_id if above else src.owner_id,
        source_row_hash=row_hash(src), source_content_hash=content_hash(src),
    ))
    await db.flush()
    return idmap
