"""Письмо об обновлениях в оригинале веток человека. Раз в сутки (задача планировщика), одно письмо на человека
со всеми ветками. О том же самом состоянии повторно не пишем: у ветки хранится подпись набора изменений, о которых
уже сообщили. Решил все записи или изменений не осталось: подпись сбрасывается, новая правка снова вызовет письмо.
Проект: backend/docs/NOTIFICATIONS.md, раздел 5."""
import hashlib
import json
import logging

from sqlalchemy import select

from app.core.entity_registry import ENTITY_MODELS
from app.db.session import AsyncSessionLocal
from app.models.fork import Fork
from app.models.user import NotificationPrefs, User
from app.services.email import email_button, entity_url, esc, render_email_html, send_email
from app.services.fork_updates import fork_changes

log = logging.getLogger(__name__)

SETTINGS_URL = "https://miridin.com/settings/notifications"


def signature(change: dict) -> str:
    raw = json.dumps([change["changed"], change["added"], change["versions"]], sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parts(change: dict) -> str:
    out = []
    if change["changed"]:
        out.append(f"Изменено: {len(change['changed'])}")
    if change["added"]:
        out.append(f"Добавлено: {len(change['added'])}")
    return ", ".join(out)


async def _link(db, change: dict) -> str:
    rtype, rid = change["root_type"], change["root_id"]
    if rtype == "lab":
        return f"https://miridin.com/labs/{rid}"
    model = ENTITY_MODELS.get(rtype)
    row = await db.get(model, rid) if model is not None else None
    return entity_url(rtype, row.slug) if row is not None and getattr(row, "slug", None) else "https://miridin.com/feed"


async def _one_user(db, user_id: int) -> None:
    user = await db.get(User, user_id)
    if user is None:
        return
    prefs = (await db.execute(select(NotificationPrefs).where(NotificationPrefs.user_id == user_id))).scalar_one_or_none()
    changes = await fork_changes(db, user_id)
    forks = {f.id: f for f in (await db.execute(
        select(Fork).where(Fork.user_id == user_id, Fork.state == "ready"))).scalars().all()}
    active = {c["fork_id"] for c in changes}
    for fid, fork in forks.items():
        if fid not in active and fork.notified_signature is not None:
            fork.notified_signature = None  # все решено: если оригинал изменится снова, напишем снова
    if prefs is not None and not prefs.fork_updates:
        await db.commit()
        return
    fresh = []
    for c in changes:
        sig = signature(c)
        if forks[c["fork_id"]].notified_signature != sig:
            fresh.append((c, sig))
    if not fresh:
        await db.commit()
        return

    links = [await _link(db, c) for c, _ in fresh]
    text_lines = [f"«{c['title']}»: {_parts(c)}\n{link}" for (c, _), link in zip(fresh, links)]
    rows = "".join(
        f'<p style="margin:0 0 10px 0;"><a href="{esc(link)}" style="color:#4dcfa6;">«{esc(c["title"])}»</a><br>'
        f'<span style="color:rgba(242,239,233,0.45);font-size:13px;">{esc(_parts(c))}</span></p>'
        for (c, _), link in zip(fresh, links)
    )
    await send_email(
        to=user.email,
        subject="Обновления в оригинале ваших веток в Meridian",
        body="В оригинале ваших веток есть изменения.\n\n" + "\n\n".join(text_lines)
             + f"\n\nОтключить такие письма: {SETTINGS_URL}",
        html=render_email_html(
            preheader=esc("В оригинале ваших веток есть изменения"),
            body_html=(
                '<p style="margin:0 0 14px 0;">В оригинале ваших веток есть изменения:</p>'
                f"{rows}"
                f'{email_button(links[0], "Посмотреть")}'
                f'<p style="margin:18px 0 0 0;font-size:12px;color:rgba(242,239,233,0.45);">'
                f'Такие письма можно отключить в <a href="{SETTINGS_URL}" style="color:#4dcfa6;">настройках уведомлений</a>.</p>'
            ),
        ),
    )
    for c, sig in fresh:
        forks[c["fork_id"]].notified_signature = sig
    await db.commit()


async def send_fork_update_emails() -> None:
    """Раз в сутки. Сбой по одному человеку не останавливает остальных; неотправленное повторится завтра."""
    from app.core.entity_registry import get_system_user_id

    async with AsyncSessionLocal() as db:
        db.sync_session.info["actor_id"] = await get_system_user_id(db)  # задача без HTTP-контекста
        user_ids = (await db.execute(
            select(Fork.user_id).where(Fork.state == "ready", Fork.root_type.is_not(None)).distinct()
        )).scalars().all()
        for uid in user_ids:
            try:
                await _one_user(db, uid)
            except Exception:
                log.exception("fork update email failed for user %s", uid)
                await db.rollback()
