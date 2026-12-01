"""Связь прогноз -> гипотеза в поле predictions.hypothesis_id (без строки Link) для ленты карточками:
лента, страница записи, сборки и счетчик связей должны говорить одно и то же."""
import json
from datetime import datetime, timezone

import pytest

from tests.conftest import create_test_user
from tests.test_feed_groups_api import _get, _group_of, _link, _login, _rec
from tests.test_personal_cores_api import _assign

PUB = "/api/v1/feed/groups/public"


async def _pair(uid, *, confirms=True, hyp=None, pred=None):
    h = ("hypothesis", await _rec("hypothesis", uid, **{"visibility": "public", **(hyp or {})}))
    p = ("prediction", await _rec("prediction", uid, **{"visibility": "public", "hypothesis_id": h[1],
                                                        "confirms_hypothesis_if_true": confirms, **(pred or {})}))
    return p, h


async def _card(client, key):
    r = await client.get(f"/api/v1/feed/groups/entity/{key[0]}/{key[1]}")
    assert r.status_code == 200, r.text
    return r.json()


def _key(item):
    return item["type"], item["entity_id"]


def _items(group):
    return [group["core"], *[m["item"] for m in group["members"]]]


def _relations(group):
    return {_key(m["item"]): m["relation"] for m in group["members"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("confirms,kind", [(True, "подтверждает"), (False, "опровергает")])
async def test_field_only_link_agrees_in_feed_record_pages_and_counter(client, confirms, kind):
    u = await create_test_user(f"pf_a{int(confirms)}")
    p, h = await _pair(u.id, confirms=confirms)
    await _login(client, u.username)
    group = _group_of(await _get(client), p)
    assert {_key(i) for i in _items(group)} == {p, h}, "прогноз и гипотеза должны быть в одной карточке"
    assert _relations(group) == {p: kind}
    assert [i["has_links"] for i in _items(group)] == [True, True]
    for core, other in ((p, h), (h, p)):
        card = await _card(client, core)
        assert _relations(card) == {other: kind}
        assert card["core"]["has_links"] is True
        assert (await client.get(f"/api/v1/{core[0]}/{core[1]}/preview")).json()["links_count"] == 1
        related = (await client.get(f"/api/v1/graph/related/{core[0]}/{core[1]}")).json()["related"]
        assert sum(1 for items in related.values() for i in items if i["direct"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("link_kind", ["связано", "опровергает", "подтверждает"])
async def test_field_and_link_on_the_same_pair_give_one_member_with_the_field_kind(client, reverse, link_kind):
    """Поле участвует в сигнале гипотезы, поэтому для пары с обоими источниками показывается вид по полю."""
    u = await create_test_user("pf_b")
    p, h = await _pair(u.id, confirms=True)
    await _link(u.id, *((h, p) if reverse else (p, h)), link_kind)
    await _login(client, u.username)
    for group in (_group_of(await _get(client), p), await _card(client, p), await _card(client, h)):
        assert len(group["members"]) == 1 and group["internal"] == []
        assert group["members"][0]["relation"] == "подтверждает"


@pytest.mark.asyncio
async def test_field_link_between_two_satellites_is_kept_as_internal(client):
    u = await create_test_user("pf_c")
    p, h = await _pair(u.id, confirms=False)
    o = ("observation", await _rec("observation", u.id, visibility="public"))
    await _link(u.id, p, o)
    await _link(u.id, h, o)
    await _link(u.id, h, p, "подтверждает")
    await _login(client, u.username)
    card = await _card(client, o)
    assert len(card["internal"]) == 1
    dumped = json.dumps(card["internal"], ensure_ascii=False)
    assert "опровергает" in dumped and "подтверждает" not in dumped


@pytest.mark.asyncio
@pytest.mark.parametrize("hidden", ["trashed_hyp", "private_hyp", "trashed_pred", "private_pred"])
async def test_hidden_end_of_a_field_link_creates_no_link_and_is_not_disclosed(client, hidden):
    """Смотрит гость."""
    owner = await create_test_user(f"pf_d_{hidden}")
    extra = {"deleted_at": datetime.now(timezone.utc)} if hidden.startswith("trashed") else {"visibility": "private"}
    on_hyp = hidden.endswith("hyp")
    secret = {"name" if on_hyp else "title": "SECRET-FIELD-QQ"}
    p, h = await _pair(owner.id, hyp={**extra, **secret} if on_hyp else None,
                       pred=None if on_hyp else {**extra, **secret})
    visible = p if on_hyp else h
    page = await _get(client)
    card = await _card(client, visible)
    group = _group_of(page, visible)
    assert group["members"] == [] and group["core"]["has_links"] is False
    assert card["members"] == [] and card["core"]["has_links"] is False
    assert "SECRET-FIELD-QQ" not in json.dumps([page, card], ensure_ascii=False)


@pytest.mark.asyncio
async def test_assembly_and_waiting_list_see_the_field_link(client):
    u = await create_test_user("pf_e")
    p, h = await _pair(u.id)
    await _login(client, u.username)
    for key in (p, h):
        r = await _assign(client, *key)
        assert r.status_code == 200, r.text
    page = await _get(client, PUB + "?mine=true&page_size=50")
    assert {_key(g["core"]) for g in page["groups"]} == {p, h}
    for g in page["groups"]:
        assert g["mine"] is True and len(g["members"]) == 1
    waiting = await _get(client, PUB + "/assignments?bucket=waiting")
    assert waiting["items"] == [] and waiting["total"] == 0


@pytest.mark.asyncio
async def test_prediction_without_field_or_rows_stays_unlinked(client):
    u = await create_test_user("pf_f")
    p = ("prediction", await _rec("prediction", u.id, visibility="public"))
    await _rec("hypothesis", u.id, visibility="public")
    await _login(client, u.username)
    assert _group_of(await _get(client), p)["core"]["has_links"] is False
    assert (await _card(client, p))["core"]["has_links"] is False
