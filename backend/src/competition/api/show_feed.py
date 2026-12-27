"""One clock and one encoded frame per tournament per API worker."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from time import monotonic
from weakref import WeakValueDictionary

from starlette.concurrency import run_in_threadpool

from competition.api.projection import Projector
from competition.domain.model import Competition
from shared.api.sse import sse_envelope, sse_event
from training_lobby.domain.model import Lobby


def _event(competition_id: str, data: dict) -> str:
    return sse_event(
        "agp.update",
        sse_envelope(
            channel="show",
            entity_id=competition_id,
            kind="snapshot" if "competition" in data else "frame",
            payload=data,
        ),
    )


@dataclass(slots=True)
class ScreenUpdate:
    sequence: int
    competition: Competition
    lobby: Lobby | None
    snapshot: dict
    delta: str | None

    def message(self, previous: int | None) -> str | None:
        if previous == self.sequence - 1:
            return self.delta
        # A late or slow viewer needs the current composition and phase too.
        return _event(self.competition.competition_id, self.snapshot)


ReadScreen = Callable[[Projector], tuple[Competition, Lobby | None, dict | None]]


class ShowFeed:
    """Readers drive the clock. There is no queue or task to drain on disconnect."""

    def __init__(self) -> None:
        self._cursor = Projector()
        self._lock = asyncio.Lock()
        self._changed = asyncio.Event()
        self._due = 0.0
        self._last: ScreenUpdate | None = None

    def _read(self, read: ReadScreen) -> tuple[ScreenUpdate, Projector]:
        # A disconnect mid-read must not advance the cursor for the remaining viewers.
        cursor = replace(self._cursor)
        competition, lobby, data = read(cursor)
        last = self._last
        if data is None:
            assert last is not None
            snapshot, delta = last.snapshot, None
        else:
            if "competition" in data:
                snapshot = data
            else:
                assert last is not None
                snapshot = {**last.snapshot, **data}
            delta = _event(competition.competition_id, data)
        sequence = last.sequence + 1 if last else 1
        return ScreenUpdate(sequence, competition, lobby, snapshot, delta), cursor

    def wake(self) -> None:
        """A host command, especially resume, must interrupt a paused clock."""
        self._changed.set()

    async def after(self, sequence: int | None, read: ReadScreen) -> ScreenUpdate:
        async with self._lock:
            if self._last is None or self._last.sequence == sequence:
                delay = self._due - monotonic()
                if delay > 0:
                    try:
                        async with asyncio.timeout(delay):
                            await self._changed.wait()
                    except TimeoutError:
                        pass
                self._changed.clear()
                self._last, self._cursor = await run_in_threadpool(self._read, read)
                self._due = monotonic() + self._cursor.interval
            return self._last


# Each live response holds a strong reference. The last disconnect releases the feed.
_feeds: WeakValueDictionary[tuple, ShowFeed] = WeakValueDictionary()


def show_feed(source: object, competition_id: str) -> ShowFeed:
    key = asyncio.get_running_loop(), source, competition_id
    feed = _feeds.get(key)
    if feed is None:
        feed = _feeds[key] = ShowFeed()
    return feed
