"""Physical file copies for forks.

Attachments and images are copied to new files of their own, never shared, so
deleting a copy cannot touch the original. Comment images are copied the same
way: each image of a copied comment gets a new file under a new server name
and the URL inside the copy's text is rewritten; the original file and the
original comment stay untouched. Files are written before their rows; on any
failure the files already written are removed. If the caller's transaction
fails after this returns, the caller must call
`discard_files(result.written)`: nothing else collects such files.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.models.entities import EntityAttachment, EntityImage
from app.models.social import EntityComment
from app.services import attachment_storage as att_storage
from app.services import comment_images
from app.services import image_processing as img
from app.services.fork_copy import clone_row
from app.services.image_processing import resolve_image_path as image_path
from app.services.repost import split_comment_content

COMMENT_IMG_DIR = comment_images.DIR
_SERVER_IMG_NAME = comment_images.SERVER_NAME
_COMMENT_IMG_URL_PREFIX = comment_images.URL_PREFIX


class ForkFilesTooLarge(Exception):
    def __init__(self, total: int, limit: int) -> None:
        super().__init__(f"{total} bytes exceed the limit of {limit}")
        self.total = total
        self.limit = limit


@dataclass
class FileCopyResult:
    written: list[str] = field(default_factory=list)
    copied: int = 0
    skipped: int = 0
    total_bytes: int = 0


def discard_files(paths) -> None:
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _write_new(directory: str, name: str, raw: bytes) -> str:
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    with open(path, "xb") as f:  # never overwrite
        f.write(raw)
    return path


async def plan_files(
    db: AsyncSession,
    idmap: dict[tuple[str, int], int],
) -> tuple[list, list, int]:
    """Read-only plan of attachment/image copies for `idmap`.

    Returns `(plan_att, plan_img, total_bytes)` without writing anything.
    """
    plan_att, plan_img = [], []
    for (etype, old_id), new_id in idmap.items():
        found = await db.execute(
            select(EntityAttachment).where(
                EntityAttachment.entity_type == etype,
                EntityAttachment.entity_id == old_id,
                EntityAttachment.deleted_at.is_(None),
            )
        )
        plan_att += [(a, new_id) for a in found.scalars().all()]
        found = await db.execute(
            select(EntityImage).where(EntityImage.entity_type == etype, EntityImage.entity_id == old_id)
        )
        plan_img += [(i, new_id) for i in found.scalars().all()]
    total = sum(a.size_bytes for a, _ in plan_att) + sum(i.size_bytes for i, _ in plan_img)
    return plan_att, plan_img, total


async def copy_files(
    db: AsyncSession,
    user,
    idmap: dict[tuple[str, int], int],
    max_bytes: int | None = None,
) -> FileCopyResult:
    """Copy attachments and images of the source records to the copies in `idmap`."""
    plan_att, plan_img, total = await plan_files(db, idmap)
    if max_bytes is not None and total > max_bytes:
        raise ForkFilesTooLarge(total, max_bytes)

    result = FileCopyResult()
    try:
        for att, new_id in plan_att:
            src = att_storage.resolve_attachment_path(att.storage_path)
            if not os.path.isfile(src):
                result.skipped += 1
                continue
            ext = att.storage_path.rsplit(".", 1)[-1] if "." in att.storage_path else ""
            new_name = att_storage.save_attachment_file(_read(src), ext)
            result.written.append(att_storage.resolve_attachment_path(new_name))
            db.add(clone_row(att, entity_id=new_id, user_id=user.id, storage_path=new_name))
            result.copied += 1
            result.total_bytes += att.size_bytes
        for im, new_id in plan_img:
            src_full, src_thumb = image_path(im.filename), image_path(im.thumb_filename)
            if not (os.path.isfile(src_full) and os.path.isfile(src_thumb)):
                result.skipped += 1
                continue
            base = uuid.uuid4().hex
            full_name = base + os.path.splitext(im.filename)[1]
            thumb_name = f"{base}_thumb" + os.path.splitext(im.thumb_filename)[1]
            result.written.append(_write_new(img.IMAGES_DIR, full_name, _read(src_full)))
            result.written.append(_write_new(img.IMAGES_DIR, thumb_name, _read(src_thumb)))
            db.add(clone_row(im, entity_id=new_id, user_id=user.id, filename=full_name, thumb_filename=thumb_name))
            result.copied += 1
            result.total_bytes += im.size_bytes
        await db.flush()
    except BaseException:
        discard_files(result.written)
        raise
    return result


async def _comment_image_plan(
    db: AsyncSession,
    idmap: dict[tuple[str, int], int],
) -> list[tuple[int, list[tuple[str, str, int | None]]]]:
    """Read-only plan of comment-image copies.

    Returns `[(new_comment_id, [(old_url, src_path, size)])]` where `size` is
    `None` when the source file is missing on disk (such entries are skipped,
    not failed).
    """
    out: list[tuple[int, list[tuple[str, str, int | None]]]] = []
    for (etype, old_id), new_id in idmap.items():
        if etype != "comment":
            continue
        src = await db.get(EntityComment, old_id)
        if src is None or src.removed_at is not None:
            continue
        _, attachments = split_comment_content(src.content or "")
        entries: list[tuple[str, str, int | None]] = []
        seen_urls: set[str] = set()
        for line in attachments:
            if line in seen_urls:
                continue
            seen_urls.add(line)
            if not line.startswith(_COMMENT_IMG_URL_PREFIX):
                continue
            filename = line.rsplit("/", 1)[-1]
            if not _SERVER_IMG_NAME.match(filename):
                continue
            src_path = os.path.join(COMMENT_IMG_DIR, filename)
            size: int | None = None
            if os.path.isfile(src_path):
                size = os.path.getsize(src_path)
            entries.append((line, src_path, size))
        if entries:
            out.append((new_id, entries))
    return out


async def plan_comment_images(db: AsyncSession, idmap: dict[tuple[str, int], int]) -> int:
    """Total bytes of comment images that would be copied (read-only, no writes)."""
    return sum(
        size for _, entries in await _comment_image_plan(db, idmap) for _, _, size in entries if size is not None
    )


async def planned_size(db: AsyncSession, idmap: dict[tuple[str, int], int]) -> tuple[int, int]:
    """(число файлов, байт), которые должна вместить ветка. Один расчет для оценки и для самого копирования."""
    att, images, total = await plan_files(db, idmap)
    sizes = [size for _, entries in await _comment_image_plan(db, idmap) for _, _, size in entries if size is not None]
    return len(att) + len(images) + len(sizes), total + sum(sizes)


async def copy_comment_images(
    db: AsyncSession,
    user,
    idmap: dict[tuple[str, int], int],
    max_bytes: int | None = None,
) -> FileCopyResult:
    """Copy comment image files and rewrite image URLs in the copied comments.

    Original comments and original files are never modified. Comments with
    `removed_at` set (archived stubs) are not copied. Missing source files are
    counted in `skipped` and do not fail the fork.
    """
    result = FileCopyResult()
    plan = await _comment_image_plan(db, idmap)
    total = sum(size for _, entries in plan for _, _, size in entries if size is not None)
    if max_bytes is not None and total > max_bytes:
        raise ForkFilesTooLarge(total, max_bytes)

    try:
        for new_id, entries in plan:
            rewrites: list[tuple[str, str]] = []
            for old_url, src_path, size in entries:
                if size is None:
                    result.skipped += 1
                    continue
                raw = _read(src_path)
                ext = src_path.rsplit(".", 1)[-1]
                new_name = f"{user.id}_{uuid.uuid4().hex}.{ext}"
                new_url = f"/api/uploads/comments/{new_name}"
                result.written.append(_write_new(COMMENT_IMG_DIR, new_name, raw))
                rewrites.append((old_url, new_url))
                result.copied += 1
                result.total_bytes += size
            if rewrites:
                copy = await db.get(EntityComment, new_id)
                content = copy.content
                for old_url, new_url in rewrites:
                    content = content.replace(old_url, new_url)
                copy.content = content
                # переписанная ссылка — не правка: дата остается датой оригинала
                flag_modified(copy, "updated_at")
        await db.flush()
    except BaseException:
        discard_files(result.written)
        raise
    return result
