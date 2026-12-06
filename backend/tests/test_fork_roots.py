"""С чего можно начинать ветку: только гипотеза и убеждение."""
import pytest

from app.services.fork_graph import FORK_ROOT_TYPES
from tests.test_lab_checkpoints import _world
from tests.test_undo import _login

MISSING = 987654321


@pytest.mark.asyncio
async def test_only_hypothesis_and_worldview_can_be_branched(client):
    await _world("fr-me", public=False)
    await _login(client, "fr-me")
    assert FORK_ROOT_TYPES == {"hypothesis", "worldview"}
    for etype in ("observation", "prediction", "question", "task"):
        est = await client.post("/api/v1/forks/estimate", json={"type": etype, "id": MISSING})
        new = await client.post("/api/v1/forks", json={"type": etype, "id": MISSING, "token": f"tok-root-{etype}-0001"})
        for r in (est, new):
            assert r.status_code == 400 and r.json()["detail"]["code"] == "root_type", (etype, r.text)
    for etype in sorted(FORK_ROOT_TYPES):
        est = await client.post("/api/v1/forks/estimate", json={"type": etype, "id": MISSING})
        new = await client.post("/api/v1/forks", json={"type": etype, "id": MISSING, "token": f"tok-root-{etype}-0002"})
        assert (est.status_code, new.status_code) == (404, 404), (etype, est.text, new.text)
