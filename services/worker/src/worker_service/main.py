from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import hashlib
import gzip
import shutil
import tempfile
from threading import Lock
from contextlib import suppress
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import httpx

from worker_service.settings import settings
from worker_service import processes, remote
from worker_service.package_cache import PackageCache
from worker_service.processes import run_command as _run_engine_command

app = FastAPI(title=settings.app_name)
logger = logging.getLogger(__name__)
_auto_poll_task: asyncio.Task[None] | None = None
_auto_poll_stop_event: asyncio.Event | None = None
_worker_registration_expires_at: float = 0.0
_worker_heartbeat_expires_at: float = 0.0
_persistent_client: httpx.Client | None = None
_package_archive_cache = PackageCache(settings.package_cache_memory_bytes)
_frozen_package_cache = PackageCache(settings.package_cache_memory_bytes)
_last_worker_status: str | None = None
_slot_lock = Lock()
# A pending long poll occupies a polling loop, but can still take a match.
_active_slots = 0
_leased_slots = 0
_active_containers: dict[str, str] = {}

SUPPORTED_RUN_KINDS: set[str] = {"single_task", "training_match", "competition_match"}
SUPPORTED_CODE_API_MODES: set[str] = {"script_based", "turn_based"}


class HeartbeatPayload(BaseModel):
    worker_id: str
    hostname: str
    available_slots: int


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.on_event("startup")
async def start_auto_poll_loop() -> None:
    global _auto_poll_stop_event, _auto_poll_task, _persistent_client
    _persistent_client = httpx.Client(timeout=settings.request_timeout_seconds)
    if not settings.auto_poll_enabled:
        return
    _auto_poll_stop_event = asyncio.Event()
    _auto_poll_task = asyncio.create_task(_auto_poll_loop(_auto_poll_stop_event))


@app.on_event("shutdown")
async def stop_auto_poll_loop() -> None:
    global _auto_poll_stop_event, _auto_poll_task, _persistent_client
    if _auto_poll_stop_event is not None:
        _auto_poll_stop_event.set()
    for run_id, name in list(_active_containers.items()):
        await asyncio.to_thread(_stop_engine, run_id, name)
    if _auto_poll_task is not None:
        _auto_poll_task.cancel()
        with suppress(asyncio.CancelledError):
            await _auto_poll_task
    _auto_poll_stop_event = None
    _auto_poll_task = None
    if _persistent_client is not None:
        _persistent_client.close()
        _persistent_client = None


@app.post("/internal/workers/heartbeat")
def heartbeat(payload: HeartbeatPayload) -> dict[str, str]:
    # В следующей итерации этот endpoint будет пробрасывать heartbeat в control plane.
    return {"worker_id": payload.worker_id, "status": "alive"}


@app.post("/internal/worker/pull-and-execute")
def pull_and_execute() -> dict[str, object]:
    return _pull_and_execute_once()


async def _auto_poll_loop(stop_event: asyncio.Event) -> None:
    await asyncio.gather(
        *(_auto_poll_slot_loop(stop_event) for _ in range(max(settings.max_slots, 1)))
    )


async def _auto_poll_slot_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            result = await asyncio.to_thread(_pull_and_execute_once)
            sleep_for = settings.auto_poll_interval_seconds
            if result.get("status") == "paused":
                sleep_for = max(settings.auto_poll_error_backoff_seconds, sleep_for)
        except Exception:
            logger.exception("Worker auto-poll iteration failed")
            sleep_for = settings.auto_poll_error_backoff_seconds

        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=max(sleep_for, 0.1))


def _pull_and_execute_once() -> dict[str, object]:
    global _active_slots
    with _slot_lock:
        if _active_slots >= settings.max_slots:
            return {"worker_id": settings.worker_id, "status": "busy"}
        _active_slots += 1
    try:
        return _pull_and_execute_in_slot()
    finally:
        with _slot_lock:
            _active_slots -= 1


def _pull_and_execute_in_slot() -> dict[str, object]:
    global _leased_slots
    client = _persistent_client
    owns_client = False
    if client is None:
        client = httpx.Client(timeout=settings.request_timeout_seconds)
        owns_client = True
    try:
        try:
            registered_status = _ensure_worker_registered(client=client)
            heartbeat_status = _best_effort_send_worker_heartbeat(client, force=True)
            effective_status = heartbeat_status or registered_status
            if not _is_worker_pull_allowed(effective_status):
                return {
                    "worker_id": settings.worker_id,
                    "status": "paused",
                    "worker_status": effective_status or "unknown",
                }
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="Worker failed to register in control plane",
            ) from exc

        try:
            pull = _request_with_retry(
                client=client,
                method="POST",
                url=f"{settings.scheduler_url}/internal/workers/pull-next",
                json_payload={
                    "worker_id": settings.worker_id,
                    "worker_labels": settings.worker_labels,
                },
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="Worker failed to pull run from scheduler",
            ) from exc
        data = pull.json()

        run_id = data.get("run_id")
        if not run_id:
            return {
                "worker_id": settings.worker_id,
                "status": "idle",
            }
        lease_id = data.get("lease_id")
        if not isinstance(lease_id, str) or not lease_id:
            raise RuntimeError(f"Scheduler did not return lease_id for run {run_id}")

        with _slot_lock:
            _leased_slots += 1
        try:
            _best_effort_send_worker_heartbeat(client, force=True)
            execution_context = _get_execution_context(client=client, run_id=run_id)
            if execution_context is None:
                raise RuntimeError(
                    f"Execution context is not available for run {run_id}"
                )
            run_kind_raw = (
                execution_context.get("run_kind")
                if execution_context is not None
                else None
            )
            if not isinstance(run_kind_raw, str):
                raise RuntimeError("Execution context is missing run_kind")
            resolved_context = _require_execution_context(
                run_id=run_id,
                run_kind=run_kind_raw,
                execution_context=execution_context,
            )

            _request_with_retry(
                client=client,
                method="POST",
                url=f"{settings.backend_api_url}/internal/runs/{run_id}/accepted",
                json_payload={
                    "worker_id": settings.worker_id,
                    "lease_id": lease_id,
                    **(
                        {"lease_generation": data["lease_generation"]}
                        if data.get("lease_generation")
                        else {}
                    ),
                },
            )

            _request_with_retry(
                client=client,
                method="POST",
                url=f"{settings.backend_api_url}/internal/runs/{run_id}/started",
                json_payload={"worker_id": settings.worker_id, "lease_id": lease_id},
            )

            payload = _execute_with_control(
                client,
                run_id,
                lease_id,
                resolved_context,
                float(data.get("lease_ttl_seconds", 30)),
            )

            renewed = _request_with_retry(
                client,
                "POST",
                f"{settings.scheduler_url}/internal/runs/renew-lease",
                {
                    "worker_id": settings.worker_id,
                    "run_id": run_id,
                    "lease_id": lease_id,
                },
            )
            if renewed.json().get("renewed") is not True:
                raise ExecutionAborted("lease_lost", False)
            _request_with_retry(
                client=client,
                method="POST",
                url=f"{settings.backend_api_url}/internal/runs/{run_id}/finished",
                json_payload={"payload": payload, "lease_id": lease_id},
            )

            _request_with_retry(
                client=client,
                method="POST",
                url=f"{settings.scheduler_url}/internal/runs/ack-finished",
                json_payload={
                    "worker_id": settings.worker_id,
                    "run_id": run_id,
                    "lease_id": lease_id,
                },
            )
        except ExecutionAborted as exc:
            if exc.terminal:
                _best_effort_ack_scheduler(client, run_id, lease_id)
            return {
                "worker_id": settings.worker_id,
                "run_id": run_id,
                "status": exc.status,
            }
        except httpx.HTTPError as exc:
            if _is_retryable_http_error(exc) and (
                remote.enabled()
                or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 409)
            ):
                # Infrastructure loss must leave the lease for recovery, not fail pupil code.
                return {"worker_id": settings.worker_id, "run_id": run_id, "status": "connection_lost"}
            reported_terminal = _best_effort_report_failed(
                client=client,
                run_id=run_id,
                lease_id=lease_id,
                error=str(exc),
            )
            if reported_terminal or (
                _is_stale_backend_run_error(exc)
                and _backend_run_is_terminal(client, run_id)
            ):
                _best_effort_ack_scheduler(
                    client=client, run_id=run_id, lease_id=lease_id
                )
            raise HTTPException(
                status_code=502, detail=f"Worker execution failed for run {run_id}"
            ) from exc
        except Exception as exc:
            if _best_effort_report_failed(
                client=client,
                run_id=run_id,
                lease_id=lease_id,
                error=str(exc),
                timed_out=isinstance(
                    exc, (GameExecutionTimeout, subprocess.TimeoutExpired)
                ),
            ):
                _best_effort_ack_scheduler(
                    client=client, run_id=run_id, lease_id=lease_id
                )
            raise HTTPException(
                status_code=500, detail=f"Worker execution failed for run {run_id}"
            ) from exc
        finally:
            with _slot_lock:
                _leased_slots -= 1
            if remote.enabled():
                remote.forget(run_id)
            _best_effort_send_worker_heartbeat(client, force=True)

        return {
            "worker_id": settings.worker_id,
            "status": "completed",
            "run_id": run_id,
        }
    finally:
        if owns_client:
            close = getattr(client, "close", None)
            if callable(close):
                close()


def _ensure_worker_registered(client: httpx.Client) -> str | None:
    global _worker_registration_expires_at, _last_worker_status
    if remote.enabled():
        remote.ensure_enrolled(client)
    now = time.monotonic()
    if now < _worker_registration_expires_at:
        return _last_worker_status

    response = _request_with_retry(
        client=client,
        method="POST",
        url=f"{settings.backend_api_url}/internal/workers/register",
        json_payload={
            "worker_id": settings.worker_id,
            "hostname": settings.hostname,
            "capacity_total": settings.max_slots,
            "labels": settings.worker_labels,
        },
    )
    payload = response.json()
    status = payload.get("status")
    _worker_registration_expires_at = now + max(
        settings.worker_registration_ttl_seconds, 1.0
    )
    if isinstance(status, str):
        _last_worker_status = status
    return _last_worker_status


def _require_execution_context(
    *,
    run_id: str,
    run_kind: str,
    execution_context: dict[str, object] | None,
) -> dict[str, object]:
    if execution_context is None:
        raise RuntimeError(f"Execution context is not available for run {run_id}")
    if run_kind not in SUPPORTED_RUN_KINDS:
        raise RuntimeError(f"Unsupported run_kind={run_kind}")

    context_run_kind = execution_context.get("run_kind")
    if context_run_kind != run_kind:
        raise RuntimeError(
            f"Execution context run_kind mismatch for run {run_id}: "
            f"context={context_run_kind}, run={run_kind}"
        )
    code_api_mode = execution_context.get("code_api_mode")
    if code_api_mode not in SUPPORTED_CODE_API_MODES:
        raise RuntimeError(f"Unsupported code_api_mode={code_api_mode}")
    return execution_context


def _get_execution_context(
    client: httpx.Client, run_id: str
) -> dict[str, object] | None:
    try:
        response = _request_with_retry(
            client=client,
            method="GET",
            url=f"{settings.backend_api_url}/internal/runs/{run_id}/execution-context",
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return None
        raise
    context = response.json()
    digest = context.get("package_digest")
    if isinstance(digest, str) and digest not in _frozen_package_cache:
        package = _request_with_retry(
            client, "GET", f"{settings.backend_api_url}/internal/runs/{run_id}/package"
        )
        raw = package.content
        if len(raw) > 64 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != digest:
            raise RuntimeError("Game package digest mismatch or package too large")
        _frozen_package_cache[digest] = raw
    return context


def _execute_manifest_game(context: dict[str, object]) -> dict[str, object]:
    digest = context.get("package_digest")
    if isinstance(digest, str):
        raw = _frozen_package_cache.get(digest)
        if raw is None or hashlib.sha256(raw).hexdigest() != digest:
            raise RuntimeError("Frozen game package is unavailable")
        with tempfile.TemporaryDirectory(prefix="agp-game-") as directory:
            package_dir = Path(directory).resolve()
            with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
                total = 0
                for member in archive.getmembers():
                    target = (package_dir / member.name).resolve()
                    total += member.size
                    if (
                        not member.isfile()
                        or package_dir not in target.parents
                        or total > 64 * 1024 * 1024
                    ):
                        raise RuntimeError("Unsafe game package entry")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with (
                        archive.extractfile(member) as source,
                        target.open("wb") as output,
                    ):
                        shutil.copyfileobj(source, output)
            return _execute_package(context, package_dir)
    return _execute_package(context)


def _execute_package(
    context: dict[str, object], frozen_dir: Path | None = None
) -> dict[str, object]:
    package_dir_raw = context.get("game_package_dir")
    entrypoint_raw = context.get("engine_entrypoint")
    if not isinstance(package_dir_raw, str) or not isinstance(entrypoint_raw, str):
        raise RuntimeError(
            "Execution context is missing game package or engine entrypoint"
        )

    games_root = Path(settings.games_root).resolve()
    package_dir = frozen_dir or (games_root / package_dir_raw).resolve()
    engine_path = (package_dir / entrypoint_raw).resolve()
    root = frozen_dir or games_root
    if root not in engine_path.parents or not engine_path.is_file():
        raise RuntimeError(f"Engine entrypoint is not available: {entrypoint_raw}")

    if settings.execution_mode == "docker":
        return _execute_manifest_game_in_docker(
            package_dir=package_dir,
            entrypoint=entrypoint_raw,
            context=context,
        )
    if settings.execution_mode == "local_process":
        return _execute_manifest_game_locally(
            package_dir=package_dir,
            engine_path=engine_path,
            context=context,
        )

    raise RuntimeError(f"Unsupported execution mode: {settings.execution_mode}")


def _execute_manifest_game_locally(
    package_dir: Path,
    engine_path: Path,
    context: dict[str, object],
) -> dict[str, object]:
    env = os.environ.copy()
    env["AGP_RUN_CONTEXT"] = json.dumps(context, ensure_ascii=False)
    env["AGP_OUTPUT_LIMIT_BYTES"] = str(settings.engine_output_limit_bytes)
    with tempfile.TemporaryDirectory(prefix="agp-input-") as directory:
        if len(env["AGP_RUN_CONTEXT"].encode()) > 96000:
            path = Path(directory) / "context.json"
            path.write_text(env.pop("AGP_RUN_CONTEXT"), encoding="utf-8")
            env["AGP_CONTEXT_PATH"] = str(path)
        completed = _run_engine_command(
            [
                sys.executable,
                str(Path(__file__).with_name("game_runtime.py")),
                str(engine_path),
            ],
            context=context,
            cwd=str(package_dir),
            env=env,
            text=True,
            capture_output=True,
            timeout=_engine_timeout_seconds(context),
            check=False,
        )
    if completed.returncode != 0:
        stderr = completed.stderr.strip()
        raise RuntimeError(f"Game engine exited with {completed.returncode}: {stderr}")

    return _parse_engine_payload(completed.stdout)


def _execute_manifest_game_in_docker(
    package_dir: Path,
    entrypoint: str,
    context: dict[str, object],
) -> dict[str, object]:
    context_json = json.dumps(context, ensure_ascii=False)
    large = len(context_json.encode()) > 96000
    package_archive = (_build_package_archive(package_dir, context_json.encode()) if large
                       else _build_package_archive(package_dir))
    container_name = str(
        context.get("runtime_container_name") or _docker_container_name(context)
    )
    timeout_seconds = _engine_timeout_seconds(context)

    command = [
        settings.docker_binary,
        "run",
        "--name",
        container_name,
        "--label",
        "ai-game-engine.managed=true",
        "--label",
        f"ai-game-engine.run_id={_docker_label_value(context.get('run_id'))}",
        "--label",
        f"ai-game-engine.worker_id={_docker_label_value(settings.worker_id)}",
        "--rm",
        "-i",
        "--log-driver",
        settings.docker_log_driver,
        "--log-opt",
        f"max-size={settings.docker_log_max_size}",
        "--log-opt",
        f"max-file={settings.docker_log_max_file}",
        "--network",
        settings.docker_network_mode,
        "--cpus",
        settings.docker_cpu_limit,
        "--memory",
        settings.docker_memory_limit,
        "--pids-limit",
        str(settings.docker_pids_limit),
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--tmpfs",
        f"/tmp:size={settings.docker_tmpfs_size},mode=1777,noexec,nosuid,nodev",
        "--tmpfs",
        f"/workspace:size={settings.docker_tmpfs_size},mode=1777,noexec,nosuid,nodev",
        "-e",
        "AGP_CONTEXT_PATH=.agp-runtime/context.json" if large else f"AGP_RUN_CONTEXT={context_json}",
        "-e",
        f"AGP_OUTPUT_LIMIT_BYTES={settings.engine_output_limit_bytes}",
        settings.docker_image,
        "/bin/sh",
        "-c",
        (
            "set -eu; "
            "mkdir -p /workspace/game; "
            "tar -xzf - -C /workspace/game; "
            "cd /workspace/game; "
            'python .agp-runtime/supervisor.py "$1" "$2"'
        ),
        "sh",
        entrypoint,
        str(timeout_seconds),
    ]
    try:
        completed = _run_engine_command(
            command,
            context=context,
            input=package_archive,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Docker binary not found: {settings.docker_binary}"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        _force_remove_docker_container(container_name)
        raise RuntimeError(
            f"Game engine timed out after {timeout_seconds:.1f}s"
        ) from exc
    except processes.EngineOutputLimitExceeded:
        # Killing the Docker CLI does not stop its container.
        _force_remove_docker_container(container_name)
        raise

    stdout_text = completed.stdout.decode("utf-8", errors="replace")
    stderr_text = completed.stderr.decode("utf-8", errors="replace").strip()
    if completed.returncode == 124:
        raise GameExecutionTimeout("Game engine execution deadline exceeded")
    if completed.returncode != 0:
        raise RuntimeError(
            "Game engine in docker failed "
            f"(exit_code={completed.returncode}, image={settings.docker_image}): {stderr_text}"
        )
    return _parse_engine_payload(stdout_text)


def _engine_timeout_seconds(context: dict[str, object]) -> float:
    limit = min(settings.execution_timeout_seconds, settings.engine_timeout_cap_seconds)
    if context.get("run_kind") not in ("training_match", "competition_match"):
        limit = min(limit, settings.single_task_timeout_seconds)
    return max(0.1, limit)


def _docker_container_name(context: dict[str, object]) -> str:
    run_fragment = _docker_name_fragment(context.get("run_id"))
    worker_fragment = _docker_name_fragment(settings.worker_id)
    suffix = uuid.uuid4().hex[:12]
    return f"agp-{worker_fragment}-{run_fragment}-{suffix}"[:128]


def _docker_name_fragment(value: object) -> str:
    text = str(value) if isinstance(value, str) and value.strip() else "unknown"
    cleaned = "".join(
        char
        if ("a" <= char <= "z")
        or ("A" <= char <= "Z")
        or ("0" <= char <= "9")
        or char in "_.-"
        else "-"
        for char in text
    ).strip("-.")
    return cleaned or "unknown"


def _docker_label_value(value: object) -> str:
    return str(value) if isinstance(value, str) and value else "unknown"


def _force_remove_docker_container(container_name: str) -> None:
    try:
        subprocess.run(
            [settings.docker_binary, "rm", "-f", container_name],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        logger.exception(
            "Failed to remove timed-out docker container %s", container_name
        )


def _build_package_archive(package_dir: Path, context_bytes: bytes | None = None) -> bytes:
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        paths = [
            (path, str(path.relative_to(package_dir)))
            for path in sorted(package_dir.rglob("*"))
            if path.is_file()
            and not path.is_symlink()
            and path.suffix != ".pyc"
            and not any(
                part.startswith(".") or part == "__pycache__"
                for part in path.relative_to(package_dir).parts
            )
        ]
        paths.append(
            (Path(__file__).with_name("arena_bot_runtime.py"), ".agp-runtime/arena_bot_runtime.py")
        )
        paths.append(
            (Path(__file__).with_name("game_runtime.py"), ".agp-runtime/entry.py")
        )
        paths.append(
            (
                Path(__file__).with_name("runtime_supervisor.py"),
                ".agp-runtime/supervisor.py",
            )
        )
        paths.append(
            (Path(__file__).with_name("game_sandbox.py"), ".agp-runtime/game_sandbox.py")
        )
        paths.append(
            (Path(__file__).with_name("isolated_runtime.py"), ".agp-runtime/isolated_runtime.py")
        )
        for path, name in paths:
            data = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, BytesIO(data))
        if context_bytes is not None:
            info = tarfile.TarInfo(".agp-runtime/context.json")
            info.size = len(context_bytes)
            archive.addfile(info, BytesIO(context_bytes))
    raw = buffer.getvalue()
    if context_bytes is not None:
        return gzip.compress(raw, mtime=0)
    cache_key = hashlib.sha256(raw).hexdigest()
    cached = _package_archive_cache.get(cache_key)
    if cached is not None:
        return cached
    result = gzip.compress(raw, mtime=0)
    _package_archive_cache[cache_key] = result
    return result


def _parse_engine_payload(stdout: str) -> dict[str, object]:
    for line in reversed(stdout.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        parsed = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise RuntimeError("Game engine must print a JSON object")
        return _enforce_result_turn_limit(parsed)
    raise RuntimeError("Game engine did not print result payload")


def _enforce_result_turn_limit(payload: dict[str, object]) -> dict[str, object]:
    """Bound replay detail without changing simulation results or timestamps."""
    limit = max(int(settings.result_max_turns), 0)
    frames = payload.get("frames")
    if not isinstance(frames, list):
        return payload
    kept = [
        frame
        for frame in frames
        if (isinstance(frame, dict) and frame.get("phase") == "finished")
        or _frame_tick(frame) is None
        or _frame_tick(frame) <= limit
    ]
    dropped = len(frames) - len(kept)
    if not dropped:
        return payload
    return {
        **payload,
        "frames": kept,
        "metrics": {
            **(payload.get("metrics") or {}),
            "replay_truncated": True,
            "replay_tick_limit": limit,
            "dropped_frames": dropped,
        },
        "events": [
            *(payload.get("events") or []),
            {
                "type": "replay_truncated",
                "message": "Сокращена запись реплея; результат партии сохранен.",
                "dropped_frames": dropped,
            },
        ],
    }


def _frame_tick(frame: object) -> int | None:
    if not isinstance(frame, dict):
        return None

    tick = frame.get("tick")
    if isinstance(tick, bool):
        return None
    if isinstance(tick, int):
        return tick
    if isinstance(tick, float) and tick.is_integer():
        return int(tick)
    return None


def _best_effort_report_failed(
    client: httpx.Client,
    run_id: str,
    lease_id: str,
    error: str,
    timed_out: bool = False,
) -> bool:
    try:
        _request_with_retry(
            client=client,
            method="POST",
            url=f"{settings.backend_api_url}/internal/runs/{run_id}/failed",
            json_payload={
                "message": error[:3000],
                "lease_id": lease_id,
                **({"timeout": True} if timed_out else {}),
            },
        )
        return True
    except httpx.HTTPError:
        return False


def _best_effort_ack_scheduler(
    client: httpx.Client, run_id: str, lease_id: str
) -> bool:
    try:
        _request_with_retry(
            client=client,
            method="POST",
            url=f"{settings.scheduler_url}/internal/runs/ack-finished",
            json_payload={
                "worker_id": settings.worker_id,
                "run_id": run_id,
                "lease_id": lease_id,
            },
        )
        return True
    except httpx.HTTPError:
        return False


def _best_effort_send_worker_heartbeat(
    client: httpx.Client,
    *,
    force: bool = False,
) -> str | None:
    global _worker_heartbeat_expires_at, _last_worker_status
    now = time.monotonic()
    if not force and now < _worker_heartbeat_expires_at:
        return _last_worker_status
    with _slot_lock:
        capacity_available = max(settings.max_slots - _leased_slots, 0)
    try:
        response = _request_with_retry(
            client=client,
            method="POST",
            url=f"{settings.backend_api_url}/internal/workers/{settings.worker_id}/heartbeat",
            json_payload={"capacity_available": capacity_available},
        )
        payload = response.json()
        status = payload.get("status")
        _worker_heartbeat_expires_at = now + max(
            settings.worker_heartbeat_interval_seconds, 0.1
        )
        if isinstance(status, str):
            _last_worker_status = status
        return _last_worker_status
    except httpx.HTTPError:
        return _last_worker_status


def _is_worker_pull_allowed(worker_status: str | None) -> bool:
    return worker_status in {None, "online"}


def _request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    json_payload: dict[str, object] | None = None,
) -> httpx.Response:
    attempts = max(settings.request_max_attempts, 1)
    base_delay_seconds = max(settings.retry_base_delay_ms, 0) / 1000.0
    max_delay_seconds = max(settings.retry_max_delay_ms, 0) / 1000.0

    for attempt in range(attempts):
        try:
            request_url, request_payload = url, json_payload
            if remote.enabled():
                request_url, request_payload, headers = remote.translate(url, json_payload)
            else:
                headers = _headers_for_request(url)
            if method == "GET":
                response = client.get(request_url, headers=headers)
            elif method == "POST":
                response = client.post(request_url, json=request_payload, headers=headers)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")

            response.raise_for_status()
            if remote.enabled():
                remote.observe(request_url, response)
            return response
        except httpx.HTTPError as exc:
            is_last_attempt = attempt == attempts - 1
            if is_last_attempt or not _is_retryable_http_error(exc):
                raise

            delay = min(base_delay_seconds * (2**attempt), max_delay_seconds)
            if delay > 0:
                time.sleep(delay)

    raise RuntimeError("Unreachable retry state")


def _headers_for_request(url: str) -> dict[str, str] | None:
    if url.startswith(f"{settings.backend_api_url.rstrip('/')}/internal/"):
        return {"X-Internal-Token": settings.internal_api_token}
    return None


def _is_retryable_http_error(exc: httpx.HTTPError) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        # Run callbacks are idempotent for a fixed lease. A concurrent
        # SQL delivery is infrastructure contention, not a bot failure.
        if status_code == 409 and exc.request.method == "POST":
            path = exc.request.url.path
            return path.endswith(("/accepted", "/started", "/finished", "/failed")) and (
                "/runs/" in path
            )
        return status_code >= 500 or status_code in {408, 425, 429}
    return True


def _is_stale_backend_run_error(exc: httpx.HTTPError) -> bool:
    if not isinstance(exc, httpx.HTTPStatusError):
        return False
    request_url = str(exc.request.url)
    prefix = f"{settings.backend_api_url.rstrip('/')}/internal/runs/"
    if remote.enabled():
        prefix = remote.base_url() + "/runs/"
    if not request_url.startswith(prefix):
        return False
    return exc.response.status_code in {404, 409, 422}


class GameExecutionTimeout(RuntimeError):
    pass


class ExecutionAborted(RuntimeError):
    def __init__(self, status: str, terminal: bool) -> None:
        self.status, self.terminal = status, terminal
        super().__init__(status)


def _get_control(client: httpx.Client, run_id: str) -> dict[str, object]:
    try:
        response = _request_with_retry(
            client, "GET", f"{settings.backend_api_url}/internal/runs/{run_id}/control"
        )
        return response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return {"status": "missing"}
        raise


def _backend_run_is_terminal(client: httpx.Client, run_id: str) -> bool:
    try:
        return _get_control(client, run_id).get("status") in {
            "finished",
            "failed",
            "timeout",
            "canceled",
            "missing",
        }
    except httpx.HTTPError:
        return False


def _execute_with_control(
    client: httpx.Client,
    run_id: str,
    lease_id: str,
    context: dict[str, object],
    ttl: float,
) -> dict[str, object]:
    context = {**context, "runtime_container_name": _docker_container_name(context)}
    renewed = _request_with_retry(
        client,
        "POST",
        f"{settings.scheduler_url}/internal/runs/renew-lease",
        {"worker_id": settings.worker_id, "run_id": run_id, "lease_id": lease_id},
    )
    if renewed.json().get("renewed") is not True:
        raise ExecutionAborted("lease_lost", False)
    processes.prepare(run_id)
    with _slot_lock:
        _active_containers[run_id] = str(context["runtime_container_name"])
    last_renew = time.monotonic()
    interval = max(0.05, min(0.5, ttl / 4))
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_execute_manifest_game, context)
    try:
        while True:
            try:
                result = future.result(timeout=interval)
                if context.get("run_kind") == "competition_match":
                    placements = result.get("placements")
                    if isinstance(placements, dict) and len(
                        set(placements.values())
                    ) < len(placements):
                        result["tie_resolution"] = "explicit_tie"
                return result
            except FutureTimeout:
                if future.done():
                    raise
            control = _get_control(client, run_id)
            status = str(control.get("status"))
            terminal = status in {
                "finished",
                "failed",
                "timeout",
                "canceled",
                "missing",
            }
            if terminal or control.get("lease_id") != lease_id:
                raise ExecutionAborted(status if terminal else "lease_lost", terminal)
            if time.monotonic() - last_renew >= max(0.1, min(ttl / 4, 5)):
                response = _request_with_retry(
                    client,
                    "POST",
                    f"{settings.scheduler_url}/internal/runs/renew-lease",
                    {
                        "worker_id": settings.worker_id,
                        "run_id": run_id,
                        "lease_id": lease_id,
                    },
                )
                if response.json().get("renewed") is not True:
                    raise ExecutionAborted("lease_lost", False)
                last_renew = time.monotonic()
                _best_effort_send_worker_heartbeat(client, force=True)
    finally:
        if not future.done():
            _stop_engine(run_id, str(context["runtime_container_name"]))
        executor.shutdown(wait=True, cancel_futures=True)
        processes.forget(run_id)
        with _slot_lock:
            _active_containers.pop(run_id, None)


def _stop_engine(run_id: str, container_name: str) -> None:
    processes.stop(run_id)
    if settings.execution_mode == "docker":
        _force_remove_docker_container(container_name)
