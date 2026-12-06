import pytest

from app.db.session import AsyncSessionLocal
from app.models.entities import EntityEmbedding, Hypothesis, Link, Observation
from tests.test_fork_api import _rows, _setup
from tests.test_fork_delete import _copy_ids, _forked


@pytest.mark.asyncio
async def test_fork_links_only_private_copies_and_keeps_the_vector_model(client, monkeypatch):
    _, me_id, src_id = await _setup()
    async with AsyncSessionLocal() as s:
        author = (await s.get(Observation, src_id)).user_id
        h = Hypothesis(user_id=author, name="h", slug="fg-h", date_created="2026-12-04", visibility="public")
        s.add(h)
        await s.flush()
        s.add(Link(user_id=author, from_type="observation", from_id=src_id,
                   to_type="hypothesis", to_id=h.id, link_type="related"))
        s.add(EntityEmbedding(user_id=author, entity_type="observation", entity_id=src_id,
                              text_snapshot="t", embedding=[0.5] * 1024, embedding_model="fg-model"))
        await s.commit()
    fid = await _forked(client, monkeypatch, src_id)
    (oid,) = await _copy_ids(fid)
    (hid,) = await _copy_ids(fid, "hypothesis")
    (vec,) = await _rows(EntityEmbedding, EntityEmbedding.entity_type == "observation", EntityEmbedding.entity_id == oid)
    assert (vec.user_id, vec.embedding_model, float(vec.embedding[0])) == (me_id, "fg-model", 0.5)
    assert [(x.from_id, x.to_id) for x in await _rows(Link, Link.user_id == me_id)] == [(oid, hid)]
    for model, cid in ((Observation, oid), (Hypothesis, hid)):
        (copy,) = await _rows(model, model.id == cid)
        assert (copy.visibility, copy.lab_id) == ("private", None)
