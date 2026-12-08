"""Links inside copied texts point at the copies; translations of results go with the laboratory."""
import pytest
from sqlalchemy import select

from app.core.text_fields import RICH_TEXT_FIELDS
from app.db.session import AsyncSessionLocal
from app.models.entities import EntityMention, Hypothesis, Observation, Result
from app.models.i18n import ContentTranslation
from app.services.fork_mentions import remap_html
from app.services.fork_runner import run_fork
from app.services.lab_delete import erase_lab
from tests.test_fork_lab import _lab, _rec, _start
from tests.test_fork_lab_results import _new_lab_id, _result
from tests.test_fork_runner import _mk_user

HYP_FIELD = sorted(RICH_TEXT_FIELDS["Hypothesis"])[0]


def _a(etype, eid):
    return f'<p>см. <a href="meridian://{etype}/{eid}">запись</a></p>'


def test_remap_changes_only_the_href_of_copied_targets():
    html = _a("observation", 5) + _a("observation", 55) + "<a href='meridian://hypothesis/7'>x</a> meridian://observation/5"
    out = remap_html(html, {("observation", 5): 105, ("hypothesis", 7): 207})
    assert 'href="meridian://observation/105"' in out
    assert 'href="meridian://observation/55"' in out  # 55 is not 5
    assert "href='meridian://hypothesis/207'" in out
    assert out.endswith(" meridian://observation/5")  # visible text is not a link
    assert remap_html("<p>нет ссылок</p>", {("observation", 5): 1}) == "<p>нет ссылок</p>"
    assert remap_html(None, {}) is None and remap_html("", {}) == ""


@pytest.mark.asyncio
async def test_a_fork_points_links_at_the_copies_and_leaves_the_rest_alone():
    async with AsyncSessionLocal() as db:
        author = await _mk_user(db, "flm-author")
        me = await _mk_user(db, "flm-me")
        lab = await _lab(db, author, public=True)
        other = await _lab(db, author, public=True)
        obs = await _rec(db, Observation, lab, author)
        stay = await _rec(db, Hypothesis, other, author)  # outside the forked lab: not copied
        hyp = await _rec(db, Hypothesis, lab, author)
        setattr(hyp, HYP_FIELD, _a("observation", obs.id) + _a("hypothesis", stay.id))
        res = await _result(db, lab, author, "Итог", is_published=True)
        res.body = _a("hypothesis", hyp.id)
        await db.commit()
        obs_id, stay_id, hyp_id = obs.id, stay.id, hyp.id

        fid = (await _start(db, me, lab)).id
        assert await run_fork(db, fid) == "ready"
        new_id = await _new_lab_id(db, fid)

        obs_copy = (await db.execute(select(Observation).where(Observation.lab_id == new_id))).scalar_one()
        hyp_copy = (await db.execute(select(Hypothesis).where(Hypothesis.lab_id == new_id))).scalar_one()
        text = getattr(hyp_copy, HYP_FIELD)
        assert f"meridian://observation/{obs_copy.id}" in text
        assert f"meridian://observation/{obs_id}" not in text
        assert f"meridian://hypothesis/{stay_id}" in text  # not copied: still the original

        async def targets(stype, sid):
            rows = (await db.execute(select(EntityMention).where(
                EntityMention.source_type == stype, EntityMention.source_id == sid))).scalars().all()
            return {(m.target_type, m.target_id) for m in rows}

        assert await targets("hypothesis", hyp_copy.id) == {("observation", obs_copy.id), ("hypothesis", stay_id)}
        res_copy = (await db.execute(select(Result).where(Result.lab_id == new_id))).scalar_one()
        assert res_copy.body == _a("hypothesis", hyp_copy.id)
        assert await targets("result", res_copy.id) == {("hypothesis", hyp_copy.id)}

        orig = await db.get(Hypothesis, hyp_id, populate_existing=True)
        assert f"meridian://observation/{obs_id}" in getattr(orig, HYP_FIELD)  # the original is untouched
        assert await targets("hypothesis", hyp_id) == {("observation", obs_id), ("hypothesis", stay_id)}


@pytest.mark.asyncio
async def test_erasing_a_lab_removes_the_translations_of_its_results_and_only_those():
    async with AsyncSessionLocal() as db:
        owner = await _mk_user(db, "flt-owner")
        lab = await _lab(db, owner, public=False)
        keep_lab = await _lab(db, owner, public=False)
        gone = await _result(db, lab, owner, "Уйдет")
        kept = await _result(db, keep_lab, owner, "Останется")
        for r in (gone, kept):
            db.add(ContentTranslation(entity_type="result", entity_id=r.id, field="title", source_hash="h",
                                      target_lang="en", translated_text="t"))
        await db.commit()
        gone_id, kept_id = gone.id, kept.id
        await erase_lab(db, lab)
        await db.commit()
        left = set((await db.execute(
            select(ContentTranslation.entity_id).where(ContentTranslation.entity_type == "result"))).scalars().all())
        assert gone_id not in left
        assert kept_id in left
