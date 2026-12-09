"""The fork worker pool: how many copies run at once, what a free slot means, and that the sweep keeps its rhythm."""
import asyncio
import time

import pytest

from app.services import fork_worker


class _Queue:
    def __init__(self, *items):
        self.items = list(items)

    async def blpop(self, key, timeout=0):
        return (key, self.items.pop(0)) if self.items else None


async def _idle(running):
    while running:
        await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_the_pool_runs_up_to_the_limit_at_once_and_the_next_task_waits_for_a_free_slot(monkeypatch):
    gate = asyncio.Event()
    active = peak = 0
    done = []

    async def slow(raw):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await gate.wait()
        active -= 1
        done.append(raw)
        return "ready"

    monkeypatch.setattr(fork_worker, "handle_one", slow)
    slots = asyncio.Semaphore(2)
    running: set = set()

    async def feed():
        for raw in ("a", "b", "c"):
            await slots.acquire()
            fork_worker.spawn(raw, slots, running)

    feeder = asyncio.create_task(feed())
    await asyncio.sleep(0.2)
    assert active == 2 and not feeder.done()  # the third waits for a slot
    gate.set()
    await asyncio.wait_for(feeder, 2)
    await asyncio.wait_for(_idle(running), 2)
    assert sorted(done) == ["a", "b", "c"] and peak == 2
    assert slots._value == 2  # every slot came back


@pytest.mark.asyncio
async def test_a_failed_task_frees_its_slot(monkeypatch):
    async def boom(raw):
        raise RuntimeError("boom")

    monkeypatch.setattr(fork_worker, "handle_one", boom)
    slots = asyncio.Semaphore(1)
    running: set = set()
    await slots.acquire()
    task = fork_worker.spawn("x", slots, running)
    await asyncio.wait_for(task, 2)
    await asyncio.wait_for(_idle(running), 2)
    assert slots._value == 1


@pytest.mark.asyncio
async def test_the_sweep_keeps_its_rhythm_while_every_slot_is_busy(monkeypatch):
    swept = []

    async def sweep():
        swept.append(1)
        return []

    monkeypatch.setattr(fork_worker, "sweep_once", sweep)
    monkeypatch.setattr(fork_worker, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(fork_worker, "SWEEP_INTERVAL", 0)
    slots = asyncio.Semaphore(1)
    await slots.acquire()  # the only slot is taken
    state = {"at": 0.0}
    await asyncio.wait_for(fork_worker.step(slots, set(), state), 2)
    await asyncio.wait_for(fork_worker.step(slots, set(), state), 2)
    assert len(swept) == 2


@pytest.mark.asyncio
async def test_a_queued_message_is_taken_only_when_a_slot_is_free(monkeypatch):
    seen = []

    async def handle(raw):
        seen.append(raw)
        return "ready"

    queue = _Queue("m1")
    monkeypatch.setattr(fork_worker, "handle_one", handle)
    monkeypatch.setattr(fork_worker, "redis_client", queue)
    monkeypatch.setattr(fork_worker, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(fork_worker, "SWEEP_INTERVAL", 10**9)
    slots = asyncio.Semaphore(0)  # no free slot
    running: set = set()
    state = {"at": time.monotonic()}
    await asyncio.wait_for(fork_worker.step(slots, running, state), 2)
    assert seen == [] and queue.items == ["m1"]  # the message stays in the queue
    slots.release()
    await asyncio.wait_for(fork_worker.step(slots, running, state), 2)
    await asyncio.wait_for(_idle(running), 2)
    assert seen == ["m1"] and slots._value == 1
