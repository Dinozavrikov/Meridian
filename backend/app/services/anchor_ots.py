"""Клиент OpenTimestamps: отправка корневого хеша в календари и дозревание метки до записи в блок Биткоина.

Наружу уходят только 32 байта хеша. Метка (.ots) сначала «ожидающая» (календарь обещает включить хеш в ближайшую
транзакцию), через несколько часов `upgrade` достает из календаря путь до блока и метка становится полной."""
from __future__ import annotations

import logging

from opentimestamps.calendar import CommitmentNotFoundError, RemoteCalendar
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
from opentimestamps.core.op import OpSHA256
from opentimestamps.core.serialize import BytesDeserializationContext, BytesSerializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile, Timestamp

log = logging.getLogger(__name__)

CALENDARS = (
    "https://alice.btc.calendar.opentimestamps.org",
    "https://bob.btc.calendar.opentimestamps.org",
    "https://finney.calendar.eternitywall.com",
)
TIMEOUT = 15


class AnchorUnavailable(Exception):
    """Ни один календарь не ответил: пробуем снова в следующий запуск."""


def _dump(stamp: DetachedTimestampFile) -> bytes:
    ctx = BytesSerializationContext()
    stamp.serialize(ctx)
    return ctx.getbytes()


def _load(proof: bytes) -> DetachedTimestampFile:
    return DetachedTimestampFile.deserialize(BytesDeserializationContext(proof))


def _walk(stamp: Timestamp):
    yield stamp
    for sub in stamp.ops.values():
        yield from _walk(sub)


def submit(digest: bytes, calendars=None) -> bytes:
    """Отправляет хеш во все календари, склеивает ответы в одну метку и отдает ее байтами (формат .ots)."""
    if len(digest) != 32:
        raise ValueError("digest must be 32 bytes (SHA-256)")
    detached = DetachedTimestampFile(OpSHA256(), Timestamp(digest))
    answered = 0
    for url in calendars or CALENDARS:
        try:
            detached.timestamp.merge(RemoteCalendar(url).submit(digest, timeout=TIMEOUT))
            answered += 1
        except Exception as e:
            log.warning("anchor: calendar %s did not accept the digest: %s", url, e)
    if not answered:
        raise AnchorUnavailable("no calendar accepted the digest")
    return _dump(detached)


def bitcoin_height(proof: bytes) -> int | None:
    """Высота самого раннего блока Биткоина в метке; None, пока метка ожидающая."""
    heights = [a.height for _, a in _load(proof).timestamp.all_attestations() if isinstance(a, BitcoinBlockHeaderAttestation)]
    return min(heights) if heights else None


def upgrade(proof: bytes) -> tuple[bytes, int | None]:
    """Спрашивает календари, попал ли хеш в блок; возвращает метку (дополненную, если попал) и высоту блока."""
    detached = _load(proof)
    for stamp in list(_walk(detached.timestamp)):
        for att in list(stamp.attestations):
            if not isinstance(att, PendingAttestation):
                continue
            try:
                stamp.merge(RemoteCalendar(att.uri).get_timestamp(stamp.msg, timeout=TIMEOUT))
            except CommitmentNotFoundError:
                continue  # календарь еще не вписал хеш в блок
            except Exception as e:
                log.warning("anchor: calendar %s could not upgrade the proof: %s", att.uri, e)
    out = _dump(detached)
    return out, bitcoin_height(out)
