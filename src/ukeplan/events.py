"""In-process Server-Sent Events pub/sub.

Single-process design (uvicorn runs without --workers), so a plain set of
per-client asyncio queues is enough. ``publish`` is safe to call both from
sync routes (running in a threadpool) and from async code: events are handed
to the event loop via ``call_soon_threadsafe``.
"""

import asyncio
import logging

logger = logging.getLogger("ukeplan.events")

_QUEUES: set[asyncio.Queue] = set()
_LOOP: asyncio.AbstractEventLoop | None = None

# Heartbeat interval for the SSE stream; keeps proxies and TV browsers
# (Samsung Frame) from closing idle connections.
HEARTBEAT_SECONDS = 20


def publish(kind: str) -> None:
    """Broadcast an event of ``kind`` (e.g. "items") to all SSE clients."""
    if not _QUEUES or _LOOP is None:
        return

    def _broadcast() -> None:
        for q in _QUEUES:
            q.put_nowait(kind)

    try:
        _LOOP.call_soon_threadsafe(_broadcast)
    except RuntimeError:
        # Loop shut down (e.g. during app teardown); nothing to notify.
        pass


async def subscribe():
    """Async generator yielding event kinds; ``None`` marks a heartbeat."""
    global _LOOP
    _LOOP = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    _QUEUES.add(queue)
    try:
        while True:
            try:
                yield await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                yield None
    finally:
        _QUEUES.discard(queue)
