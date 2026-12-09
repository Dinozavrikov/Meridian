"""Queue consumer for forks: runs queued forks (up to FORK_WORKER_CONCURRENCY at once) and re-queues stuck ones."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import time

from app.db.redis import redis_client
from app.db.session import AsyncSessionLocal
from app.services.fork_runner import QUEUE_KEY, requeue_stuck, run_fork

log = logging.getLogger("fork-worker")

SWEEP_INTERVAL = 60  # seconds between looks for stuck forks
POLL_SECONDS = 5  # how long one wait for a free slot or for the queue lasts, so the sweep keeps its rhythm
CONCURRENCY = max(1, int(os.environ.get("FORK_WORKER_CONCURRENCY", "2")))  # forks this worker copies at once
SHUTDOWN_GRACE = 8  # seconds the running copies get on SIGTERM; a killed copy is picked up again by the sweep
RUNNING = True


async def handle_one(raw: str) -> str:
    """Run the fork named by one queue message; a malformed message is dropped."""
    try:
        fork_id = int(json.loads(raw)["fork_id"])
    except (ValueError, KeyError, TypeError):
        log.warning("dropping malformed fork task: %r", raw[:200])
        return "invalid"
    async with AsyncSessionLocal() as db:
        return await run_fork(db, fork_id)


async def sweep_once() -> list[int]:
    async with AsyncSessionLocal() as db:
        return await requeue_stuck(db)


async def consume(raw: str) -> None:
    try:
        state = await handle_one(raw)
        print(f"[fork-worker] task finished: {state}", flush=True)
    except Exception as e:  # one failed task must not take the others down
        print(f"[fork-worker] task error: {e}", flush=True)


def spawn(raw: str, slots: asyncio.Semaphore, running: set) -> asyncio.Task:
    """Start one task in a slot the caller has already taken; the slot is given back when the task ends, however it ends."""
    task = asyncio.create_task(consume(raw))
    running.add(task)
    task.add_done_callback(lambda t: (running.discard(t), slots.release()))
    return task


async def step(slots: asyncio.Semaphore, running: set, sweep: dict) -> None:
    """One turn of the loop: sweep if it is time, then take a message only if there is a free slot for it."""
    if time.monotonic() - sweep["at"] >= SWEEP_INTERVAL:
        sweep["at"] = time.monotonic()
        requeued = await sweep_once()
        if requeued:
            print(f"[fork-worker] requeued stuck forks: {requeued}", flush=True)
    try:
        await asyncio.wait_for(slots.acquire(), timeout=POLL_SECONDS)
    except asyncio.TimeoutError:
        return  # every slot is busy: back to the top, the sweep must not wait for them
    try:
        result = await redis_client.blpop(QUEUE_KEY, timeout=POLL_SECONDS)
    except BaseException:
        slots.release()
        raise
    if not result:
        slots.release()
        return
    spawn(result[1], slots, running)


async def main() -> None:
    global RUNNING

    def stop(*_):
        global RUNNING
        RUNNING = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    slots = asyncio.Semaphore(CONCURRENCY)
    running: set[asyncio.Task] = set()
    sweep = {"at": 0.0}
    print(f"[fork-worker] started, up to {CONCURRENCY} at once", flush=True)
    while RUNNING:
        try:
            await step(slots, running, sweep)
        except Exception as e:  # the loop must survive anything
            print(f"[fork-worker] loop error: {e}", flush=True)
            await asyncio.sleep(5)
    if running:
        await asyncio.wait(set(running), timeout=SHUTDOWN_GRACE)
    print("[fork-worker] shutting down", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
