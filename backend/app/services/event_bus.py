"""In-memory per-run SSE event bus with replay buffer to avoid subscribe races."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any


class RunEventBus:
    """Broadcasts execution events to SSE subscribers and replays prior events."""

    def __init__(self) -> None:
        self._history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any] | None]]] = defaultdict(set)
        self._closed: set[str] = set()

    async def publish(self, run_id: str, event: dict[str, Any]) -> None:
        """Append event to run history and push to all live subscribers."""
        self._history[run_id].append(event)
        for queue in list(self._subscribers.get(run_id, ())):
            await queue.put(event)

    async def close(self, run_id: str) -> None:
        """Signal end-of-stream to all subscribers waiting on a run."""
        self._closed.add(run_id)
        for queue in list(self._subscribers.get(run_id, ())):
            await queue.put(None)

    async def subscribe(self, run_id: str) -> AsyncIterator[dict[str, Any]]:
        """Yield historical events first, then stream live events until run completion."""
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        existing = list(self._history.get(run_id, ()))
        already_closed = run_id in self._closed

        if not already_closed:
            self._subscribers[run_id].add(queue)

        try:
            for past_event in existing:
                yield past_event

            if already_closed:
                return

            while True:
                event = await queue.get()
                if event is None:
                    break
                yield event
        finally:
            self._subscribers[run_id].discard(queue)
