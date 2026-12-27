"""Track engine processes so cancellation also stops execution and descendants."""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
from threading import Event, Lock
from typing import Any
from worker_service.settings import settings

_lock = Lock()
_processes: dict[str, subprocess.Popen[Any]] = {}
_stops: dict[str, Event] = {}


class EngineOutputLimitExceeded(RuntimeError):
    pass


def prepare(run_id: str) -> None:
    with _lock:
        _stops[run_id] = Event()


def _kill(process: subprocess.Popen[Any]) -> None:
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # On macOS an exiting group can return EPERM between poll and killpg.
            # Only ignore the race once we have actually reaped our child.
            try:
                process.wait(timeout=0.1)
            except subprocess.TimeoutExpired:
                pass
            else:
                return
            raise


def stop(run_id: str) -> None:
    with _lock:
        event = _stops.setdefault(run_id, Event())
        event.set()
        process = _processes.get(run_id)
        if process is not None:
            _kill(process)


def forget(run_id: str) -> None:
    with _lock:
        _stops.pop(run_id, None)
        _processes.pop(run_id, None)


def run_command(
    command: list[str],
    *,
    context: dict[str, object],
    timeout: float,
    input: bytes | str | None = None,
    text: bool = False,
    **kwargs: Any,
) -> subprocess.CompletedProcess[Any]:
    run_id = str(context.get("run_id", "offline"))
    kwargs.pop("capture_output", None)
    kwargs.pop("check", None)
    # Spool stdin and output to files instead of unbounded PIPE buffers. Poll
    # the output size as well as the deadline while the process runs.
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        if input is not None:
            source.write(input.encode('utf-8') if isinstance(input, str) else input)
            source.seek(0)
        with _lock:
            if _stops.get(run_id, Event()).is_set():
                raise RuntimeError("Execution canceled before process startup")
            process = subprocess.Popen(command, stdin=source if input is not None else subprocess.DEVNULL, stdout=output,
                stderr=errors, text=text, start_new_session=True, **kwargs)
            _processes[run_id] = process
        deadline = time.monotonic() + timeout
        try:
            while True:
                if (os.fstat(output.fileno()).st_size > settings.engine_output_limit_bytes
                        or os.fstat(errors.fileno()).st_size > settings.engine_stderr_limit_bytes):
                    raise EngineOutputLimitExceeded("Game engine output limit exceeded")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    process.wait(timeout=min(.05, remaining))
                    break
                except subprocess.TimeoutExpired:
                    pass
            if (os.fstat(output.fileno()).st_size > settings.engine_output_limit_bytes
                    or os.fstat(errors.fileno()).st_size > settings.engine_stderr_limit_bytes):
                raise EngineOutputLimitExceeded("Game engine output limit exceeded")
            output.seek(0)
            errors.seek(0)
            stdout = output.read(settings.engine_output_limit_bytes + 1)
            stderr = errors.read(settings.engine_stderr_limit_bytes + 1)
            if text:
                stdout, stderr = stdout.decode('utf-8'), stderr.decode('utf-8')
            return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        finally:
            _kill(process)
            process.wait()
            with _lock:
                _processes.pop(run_id, None)
