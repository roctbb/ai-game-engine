"""One replay read for the whole class, including when a viewer reconnects."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from competition.api.show_feed import ShowFeed, show_feed


def message(update, previous):
    return json.loads(update.message(previous).split("data: ", 1)[1])


def test_class_shares_reads_and_late_viewers_receive_current_frame():
    async def scenario():
        service = object()
        competition = SimpleNamespace(competition_id="one")
        lobby = object()
        feed = show_feed(service, "one")
        assert feed is not show_feed(service, "another")
        assert feed is not show_feed(object(), "one")
        count = 0

        def read(cursor):
            nonlocal count
            count += 1
            cursor.interval = 60
            cursor.index += 1
            data = [
                {"competition": {"status": "running"}, "index": 0, "frame": {"tick": 0}},
                {"index": 1, "frame": {"tick": 1}},
                None,
                {"competition": {"status": "completed"}, "index": -1},
            ][cursor.index]
            return competition, lobby, data

        async def watch(previous):
            updates = await asyncio.wait_for(
                asyncio.gather(
                    *(show_feed(service, "one").after(previous, read) for _ in range(16))
                ),
                timeout=2,
            )
            assert all(update is updates[0] and update.lobby is lobby for update in updates)
            return updates[0]

        first = await watch(None)
        assert count == 1 and message(first, None)["kind"] == "snapshot"
        feed.wake()
        second = await watch(first.sequence)
        delta = message(second, first.sequence)
        assert delta["kind"] == "frame" and delta["payload"] == {"index": 1, "frame": {"tick": 1}}
        late = await watch(None)
        assert count == 2
        full = message(late, None)
        assert full["kind"] == "snapshot" and full["payload"]["frame"]["tick"] == 1
        assert full["payload"]["competition"]["status"] == "running"
        feed.wake()
        same = await watch(second.sequence)
        assert same.message(second.sequence) is None
        assert message(same, first.sequence)["payload"] == full["payload"]
        feed.wake()
        final = await watch(same.sequence)
        assert "frame" not in message(final, None)["payload"] and count == 4

    asyncio.run(scenario())


def test_failed_read_does_not_skip_the_next_frame():
    async def scenario():
        feed = ShowFeed()
        competition = SimpleNamespace(competition_id="one")

        def failed(cursor):
            cursor.index = 4
            raise RuntimeError("interrupted")

        def fresh(cursor):
            assert cursor.index == -1
            return competition, None, {"competition": {"status": "running"}}

        with pytest.raises(RuntimeError, match="interrupted"):
            await feed.after(None, failed)
        screen = await feed.after(None, fresh)
        assert screen.sequence == 1

    asyncio.run(scenario())
