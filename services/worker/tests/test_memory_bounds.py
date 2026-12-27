import subprocess
import sys

import pytest

from worker_service import processes
from worker_service.game_runtime import BoundedOutput
from worker_service.package_cache import PackageCache


def test_archive_cache_spills_large_values_and_enforces_resident_byte_budget():
    cache = PackageCache(memory_bytes=8, max_entries=3)
    cache['small'] = b'12345678'
    cache['large'] = b'x' * 1024
    assert cache.resident_bytes <= 8
    assert cache['small'] == b'12345678'
    assert cache['large'] == b'x' * 1024
    assert cache.resident_bytes <= 8
    cache['next'] = b'abcd'
    assert cache['small'] == b'12345678'  # Re-read a cold entry from disk.
    assert cache.resident_bytes <= 8
    cache['fourth'] = b'z'
    assert len(cache) == 3
    assert 'large' not in cache
    cache.clear()
    assert cache.resident_bytes == 0 and not cache


def test_spooled_process_preserves_large_stdin_across_timeout_polls():
    data = b'x' * 200000
    result = processes.run_command([sys.executable, '-c',
        'import sys,time; time.sleep(.15); print(len(sys.stdin.buffer.read()))'],
        context={'run_id': 'spool-input'}, timeout=5, input=data)
    assert result.returncode == 0 and result.stdout == b'200000\n'


@pytest.mark.parametrize('stream', ['stdout', 'stderr'])
def test_process_output_limit_kills_producer_and_cleans_tracking(monkeypatch, stream):
    monkeypatch.setattr(processes.settings, 'engine_output_limit_bytes', 1024)
    monkeypatch.setattr(processes.settings, 'engine_stderr_limit_bytes', 1024)
    with pytest.raises(RuntimeError, match='output limit'):
        processes.run_command([sys.executable, '-c',
            f'import sys; sys.{stream}.write("x" * 100000)'],
            context={'run_id': 'flood'}, timeout=5)
    assert 'flood' not in processes._processes


@pytest.mark.parametrize("exited", [True, False])
def test_group_signal_denial_is_only_ignored_after_exit(monkeypatch, exited):
    from unittest.mock import Mock

    child = Mock(pid=42)
    child.poll.return_value = None
    if not exited:
        child.wait.side_effect = subprocess.TimeoutExpired("engine", 0.1)
    monkeypatch.setattr(processes.os, "killpg", Mock(side_effect=PermissionError("group disappeared")))
    if exited:
        processes._kill(child)
    else:
        with pytest.raises(PermissionError, match="group disappeared"):
            processes._kill(child)
    child.wait.assert_called_once_with(timeout=0.1)


def test_spooled_process_timeout_still_stops_the_process():
    with pytest.raises(subprocess.TimeoutExpired):
        processes.run_command([sys.executable, '-c', 'import time; time.sleep(10)'],
                              context={'run_id': 'timeout'}, timeout=.1)
    assert 'timeout' not in processes._processes


def test_output_limit_also_removes_the_docker_container(monkeypatch, tmp_path):
    from unittest.mock import Mock
    from worker_service import main
    package = tmp_path / 'game'
    package.mkdir()
    (package / 'engine.py').write_text('print("game")')
    monkeypatch.setattr(main.settings, 'games_root', str(tmp_path))
    monkeypatch.setattr(main.settings, 'execution_mode', 'docker')
    def flood(*args, **kwargs):
        raise processes.EngineOutputLimitExceeded('Game engine output limit exceeded')
    monkeypatch.setattr(main, '_run_engine_command', flood)
    remove = Mock()
    monkeypatch.setattr(main, '_force_remove_docker_container', remove)
    with pytest.raises(processes.EngineOutputLimitExceeded):
        main._execute_manifest_game({'game_package_dir': 'game', 'engine_entrypoint': 'engine.py',
                                     'runtime_container_name': 'memory-flood'})
    remove.assert_called_once_with('memory-flood')


def test_runtime_spools_noise_but_preserves_final_json_and_bounds_bytes(monkeypatch):
    monkeypatch.setenv('AGP_OUTPUT_LIMIT_BYTES', '1024')
    output = BoundedOutput()
    try:
        output.write('debug\n' * 100)
        output.write('{"score": 1}\n')
        assert output.last_line().strip() == '{"score": 1}'
        with pytest.raises(RuntimeError, match='output limit'):
            output.write('я' * 1000)
    finally:
        output.stream.close()
