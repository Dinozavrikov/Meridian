"""Queue consumer for forks: runs queued forks and re-queues stuck ones."""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import time

from app.db.redis import redis_client
from app.db.session import AsyncSessionLocal
from app.services.fork_runner import QUEUE_KEY, requeue_stuck, run_fork

log = logging.getLogger("fork-worker")

SWEEP_INTERVAL = 60  # seconds between looks for stuck forks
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


async def main() -> None:
    global RUNNING

    def stop(*_):
        global RUNNING
        RUNNING = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    last_sweep = 0.0
    print("[fork-worker] started", flush=True)
    while RUNNING:
        try:
            if time.monotonic() - last_sweep >= SWEEP_INTERVAL:
                last_sweep = time.monotonic()
                requeued = await sweep_once()
                if requeued:
                    print(f"[fork-worker] requeued stuck forks: {requeued}", flush=True)
            result = await redis_client.blpop(QUEUE_KEY, timeout=5)
            if not result:
                continue
            state = await handle_one(result[1])
            print(f"[fork-worker] task finished: {state}", flush=True)
        except Exception as e:  # the loop must survive anything
            print(f"[fork-worker] loop error: {e}", flush=True)
            await asyncio.sleep(5)
    print("[fork-worker] shutting down", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
