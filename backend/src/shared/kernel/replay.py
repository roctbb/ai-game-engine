"""Playback time belongs to the recording. It never advances the simulation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

# Divide timedeltas directly. A float round trip via seconds can put an
# exact frame boundary just below its integer millisecond timestamp.
MILLISECOND = timedelta(milliseconds=1)

# Sparse (frame index, extra milliseconds) pairs in playback order.
Holds = tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class ReplayTiming:
    frame_count: int
    frame_ms: int
    holds: Holds = ()

    def start_ms(self, index: int) -> int:
        return index * self.frame_ms + sum(extra for i, extra in self.holds if i < index)

    @property
    def duration_ms(self) -> int:
        return self.start_ms(self.frame_count)

    @property
    def reveal_ms(self) -> int:
        # Keep the existing final-frame dwell, plus any emphasis on that last move.
        return max(0, self.duration_ms - self.frame_ms)

    def index_at(self, elapsed_ms: float) -> int:
        for index, extra in self.holds:
            if elapsed_ms < index * self.frame_ms:
                break
            if elapsed_ms < (index + 1) * self.frame_ms + extra:
                return index
            elapsed_ms -= extra
        return max(0, min(self.frame_count - 1, int(elapsed_ms / self.frame_ms)))
