"""Bound resident archive bytes; keep cold packages on disk until LRU eviction."""
from collections import OrderedDict
from collections.abc import Iterator, MutableMapping
from pathlib import Path
import tempfile
from threading import RLock


class PackageCache(MutableMapping[str, bytes]):
    def __init__(self, memory_bytes: int, max_entries: int = 32):
        self.memory_bytes = max(0, memory_bytes)
        self.max_entries = max(1, max_entries)
        self.resident_bytes = 0
        self._entries: OrderedDict[str, Path] = OrderedDict()
        self._memory: OrderedDict[str, bytes] = OrderedDict()
        self._directory = None
        self._lock = RLock()

    def __getitem__(self, key: str) -> bytes:
        with self._lock:
            path = self._entries[key]
            self._entries.move_to_end(key)
            if key in self._memory:
                self._memory.move_to_end(key)
                return self._memory[key]
            data = path.read_bytes()
            self._remember(key, data)
            return data

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._entries

    def _remember(self, key: str, data: bytes) -> None:
        previous = self._memory.pop(key, None)
        if previous is not None:
            self.resident_bytes -= len(previous)
        if len(data) > self.memory_bytes:
            return
        while self._memory and self.resident_bytes + len(data) > self.memory_bytes:
            _, old = self._memory.popitem(last=False)
            self.resident_bytes -= len(old)
        self._memory[key] = data
        self.resident_bytes += len(data)

    def __setitem__(self, key: str, data: bytes) -> None:
        with self._lock:
            if self._directory is None:
                self._directory = tempfile.TemporaryDirectory(prefix='arena-packages-')
            # NamedTemporaryFile avoids treating a package digest as a path.
            with tempfile.NamedTemporaryFile(dir=self._directory.name, delete=False) as target:
                try:
                    target.write(data)
                except BaseException:
                    Path(target.name).unlink(missing_ok=True)
                    raise
                path = Path(target.name)
            if key in self._entries:
                del self[key]
            self._entries[key] = path
            self._remember(key, data)
            while len(self._entries) > self.max_entries:
                del self[next(iter(self._entries))]

    def __delitem__(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key).unlink(missing_ok=True)
            old = self._memory.pop(key, None)
            if old is not None:
                self.resident_bytes -= len(old)

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            return iter(tuple(self._entries))

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        with self._lock:
            for key in list(self._entries):
                del self[key]
