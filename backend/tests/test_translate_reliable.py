"""В кеш переводов попадает только надежно сопоставленное: по ключу, а не по порядку значений."""
import json

import httpx
import pytest

from app.services import ai
from tests.conftest import create_test_user

THREE = {"a.one": "Один", "a.two": "Два", "a.three": "Три"}


def _model(monkeypatch, *replies):
    """Ответы по очереди, последний повторяется. Возвращает то, что просили перевести в каждом вызове."""
    asked = []

    async def fake(prompt, *args, **kwargs):
        asked.append(json.loads(prompt.rsplit("\n\n", 1)[1]))
        reply = replies[min(len(asked), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
    monkeypatch.setattr(ai, "_call_llm", fake)
    return asked


@pytest.mark.asyncio
async def test_permutation_is_never_matched_by_order(monkeypatch):
    asked = _model(monkeypatch, {"a.three": "Three", "a.two": "Two", "uno": "One"}, {"a.one": "One"})
    assert await ai.translate_strings(THREE, "en") == {"a.one": "One", "a.two": "Two", "a.three": "Three"}
    assert asked[1] == {"a.one": "Один"}


@pytest.mark.asyncio
async def test_omission_keeps_the_rest_and_retries_once(monkeypatch):
    asked = _model(monkeypatch, {"a.one": "One", "a.three": "Three"}, {})
    assert await ai.translate_strings(THREE, "en") == {"a.one": "One", "a.three": "Three"}
    assert asked == [THREE, {"a.two": "Два"}]


@pytest.mark.asyncio
async def test_extra_key_is_ignored(monkeypatch):
    asked = _model(monkeypatch, {"a.one": "One", "a.two": "Two", "a.three": "Three", "x": "Y"})
    assert await ai.translate_strings(THREE, "en") == {"a.one": "One", "a.two": "Two", "a.three": "Three"}
    assert len(asked) == 1


@pytest.mark.asyncio
async def test_values_that_are_not_text_are_rejected(monkeypatch):
    _model(monkeypatch, {"a.one": None, "a.two": {"x": 1}, "a.three": "  ", "a.ok": "Fine"}, {})
    assert await ai.translate_strings({**THREE, "a.ok": "Хорошо"}, "en") == {"a.ok": "Fine"}


@pytest.mark.asyncio
async def test_placeholder_mismatch_is_rejected_and_retried(monkeypatch):
    asked = _model(monkeypatch, {"a.n": "{count} more"}, {"a.n": "{n} more"})
    assert await ai.translate_strings({"a.n": "Еще {n}"}, "en") == {"a.n": "{n} more"}
    assert len(asked) == 2


@pytest.mark.asyncio
async def test_markers_are_left_to_html_restore(monkeypatch):
    asked = _model(monkeypatch, {"a.h": "see the link"})
    assert await ai.translate_strings({"a.h": "см. [[0]]ссылку[[1]]"}, "en") == {"a.h": "see the link"}
    assert len(asked) == 1


@pytest.mark.asyncio
async def test_duplicate_key_in_reply_is_not_trusted(monkeypatch):
    asked = _model(monkeypatch, '{"a.one": "X", "a.one": "Y", "a.two": "Two"}', {"a.one": "One"})
    got = await ai.translate_strings({"a.one": "Один", "a.two": "Два"}, "en")
    assert got == {"a.one": "One", "a.two": "Two"}
    assert asked[1] == {"a.one": "Один"}


@pytest.mark.asyncio
async def test_broken_json_is_retried(monkeypatch):
    _model(monkeypatch, '{"a.one": "On', {"a.one": "One"})
    assert await ai.translate_strings({"a.one": "Один"}, "en") == {"a.one": "One"}


@pytest.mark.asyncio
async def test_nothing_reliable_raises_after_the_limit(monkeypatch):
    asked = _model(monkeypatch, {"zzz": "?"})
    with pytest.raises(RuntimeError):
        await ai.translate_strings(THREE, "en")
    assert len(asked) == 2


@pytest.mark.asyncio
async def test_network_after_partial_keeps_the_partial(monkeypatch):
    asked = _model(monkeypatch, {"a.one": "One"}, httpx.ReadTimeout(""))
    assert await ai.translate_strings(THREE, "en") == {"a.one": "One"}
    assert len(asked) == 2


@pytest.mark.asyncio
async def test_timeout_first_is_not_retried(monkeypatch):
    asked = _model(monkeypatch, httpx.ReadTimeout(""))
    with pytest.raises(RuntimeError, match="ReadTimeout"):
        await ai.translate_strings(THREE, "en")
    assert len(asked) == 1


@pytest.mark.asyncio
async def test_renumbered_reply_cannot_shift_translations(monkeypatch):
    """Ключ равен тексту: модель пропустила первую строку и пронумеровала остальные с нуля."""
    from app.api.v1.i18n import _to_model_payload
    wire, _ = _to_model_payload({t: t for t in ("Один", "Два", "Три")})
    asked = _model(monkeypatch, {"0": "Two", "1": "Three"})
    with pytest.raises(RuntimeError):
        await ai.translate_strings(wire, "en")
    assert len(asked) == 2


def test_wire_ids_stay_unique_when_a_real_key_takes_one():
    from app.api.v1.i18n import _to_model_payload
    taken = next(iter(_to_model_payload({"Текст": "Текст"})[0]))
    wire, back = _to_model_payload({taken: "Занято", "Текст": "Текст"})
    assert len(wire) == 2 and set(back.values()) == {taken, "Текст"} and wire[taken] == "Занято"


@pytest.mark.asyncio
async def test_ui_missing_lists_the_gaps_and_caches_only_the_reliable(client, monkeypatch):
    seen = []

    async def partial(strings, lang):
        seen.append(sorted(strings))
        return {"a.b": "World"} if "a.b" in strings else {}
    monkeypatch.setattr("app.api.v1.i18n.translate_strings", partial)
    await create_test_user("i18n_rel1")
    login = await client.post("/api/v1/auth/login", json={"username": "i18n_rel1", "password": "pass12345"})
    assert login.status_code == 200
    body = {"strings": {"a.b": "Мир", "a.c": "Дом"}}
    first = (await client.post("/api/v1/i18n/ensure/en", json=body)).json()
    assert first["translations"] == {"a.b": "World"} and first["missing"] == ["a.c"]
    await client.post("/api/v1/i18n/ensure/en", json=body)
    assert seen == [["a.b", "a.c"], ["a.c"]]


@pytest.mark.asyncio
async def test_content_missing_lists_the_gaps(client, monkeypatch):
    from app.api.v1 import i18n

    async def resolve(db, user, items):
        return items

    async def partial(strings, lang):
        first = sorted(strings)[0]
        return {first: "Done"}
    monkeypatch.setattr(i18n, "resolve_content_items", resolve)
    monkeypatch.setattr(i18n, "translate_strings", partial)
    await create_test_user("i18n_rel2")
    login = await client.post("/api/v1/auth/login", json={"username": "i18n_rel2", "password": "pass12345"})
    assert login.status_code == 200
    kind, field = next((k, f) for k in sorted(i18n.TRANSLATABLE_FIELDS)
                       for f in sorted(i18n.TRANSLATABLE_FIELDS[k]) if f != "preview_html")
    items = [{"entity_type": kind, "entity_id": n, "field": field, "text": "Мир"} for n in (900001, 900002)]
    data = (await client.post("/api/v1/i18n/ensure-content/en", json={"items": items})).json()
    assert data["translations"] == {f"{kind}:900001:{field}": "Done"}
    assert data["missing"] == [f"{kind}:900002:{field}"]
