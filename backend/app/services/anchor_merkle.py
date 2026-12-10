"""Дерево Меркла для внешнего якоря снимков (устройство как в RFC 6962: листья и узлы хешируются с разными префиксами).

Зачем: в OpenTimestamps уходит один корневой хеш на много снимков, а у каждого снимка остается короткий путь
(«доказательство включения»): по нему любой человек пересчитает корень, зная только хеш своего снимка.
Чужие снимки по пути не раскрываются: в нем только непрозрачные хеши соседних ветвей."""
from __future__ import annotations

import hashlib

LEAF_TAG = b"meridian.checkpoint.v1:"


def leaf_data(commit_hash: str) -> bytes:
    """Что кладется в лист для снимка: метка формата и сам commit_hash (hex, 64 символа)."""
    if len(commit_hash) != 64:
        raise ValueError("commit_hash must be 64 hex characters")
    return LEAF_TAG + bytes.fromhex(commit_hash)


def _leaf(data: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + data).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def _split(n: int) -> int:
    k = 1
    while k * 2 < n:
        k *= 2
    return k  # the largest power of two strictly below n


def root(leaves: list[bytes]) -> bytes:
    n = len(leaves)
    if n == 0:
        raise ValueError("no leaves")
    if n == 1:
        return _leaf(leaves[0])
    k = _split(n)
    return _node(root(leaves[:k]), root(leaves[k:]))


def path(leaves: list[bytes], index: int) -> list[tuple[str, bytes]]:
    """Соседние ветви от листа к корню: ("R", хеш) значит сосед справа, ("L", хеш) слева."""
    n = len(leaves)
    if not 0 <= index < n:
        raise IndexError(index)
    if n == 1:
        return []
    k = _split(n)
    if index < k:
        return path(leaves[:k], index) + [("R", root(leaves[k:]))]
    return path(leaves[k:], index - k) + [("L", root(leaves[:k]))]


def verify(data: bytes, proof: list[tuple[str, bytes]], expected_root: bytes) -> bool:
    h = _leaf(data)
    for side, sibling in proof:
        if side == "R":
            h = _node(h, sibling)
        elif side == "L":
            h = _node(sibling, h)
        else:
            return False
    return h == expected_root
