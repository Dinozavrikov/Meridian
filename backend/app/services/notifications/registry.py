"""Реестр видов уведомлений. Центр не хранит события: каждый вид считается из состояния при чтении,
поэтому пропадающее право читать убирает пункт само. Сбой одного вида не ломает остальные."""
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Protocol

log = logging.getLogger(__name__)

ITEMS_PER_KIND = 20


@dataclass
class NotificationItem:
    kind: str
    key: str                       # стабильный ключ пункта внутри вида
    entity_type: str
    entity_id: int
    title: str
    count: int = 1
    at: datetime | None = None
    payload: dict = field(default_factory=dict)


class Provider(Protocol):
    kind: str
    email_pref: str | None         # столбец NotificationPrefs, который отключает письма этого вида

    async def count(self, db, user) -> int: ...
    async def items(self, db, user, limit: int) -> list[NotificationItem]: ...


_PROVIDERS: dict[str, Provider] = {}


def register(provider: Provider) -> None:
    _PROVIDERS[provider.kind] = provider


def unregister(kind: str) -> None:
    _PROVIDERS.pop(kind, None)


def kinds() -> list[str]:
    return list(_PROVIDERS)


async def collect_counts(db, user) -> dict:
    per: dict[str, int] = {}
    for kind, provider in list(_PROVIDERS.items()):
        try:
            async with db.begin_nested():  # ошибка запроса не должна портить транзакцию остальным видам
                n = int(await provider.count(db, user))
        except Exception:
            log.exception("notification kind %s failed to count", kind)
            continue
        if n > 0:
            per[kind] = n
    return {"total": sum(per.values()), "kinds": per}


def _dump(item: NotificationItem) -> dict:
    d = asdict(item)
    d["at"] = item.at.isoformat() if item.at else None
    return d


async def collect(db, user, limit: int = ITEMS_PER_KIND) -> list[dict]:
    groups: list[dict] = []
    for kind, provider in list(_PROVIDERS.items()):
        try:
            async with db.begin_nested():
                n = int(await provider.count(db, user))
                if n <= 0:
                    continue
                items = await provider.items(db, user, limit)
        except Exception:
            log.exception("notification kind %s failed to list", kind)
            continue
        groups.append({"kind": kind, "count": n, "items": [_dump(i) for i in items[:limit]]})
    return groups
