"""No Docker or production access. Exercise the decisions around the live switch."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def rollout():
    path = Path(__file__).resolve().parents[2] / "scripts/arena_release/deploy.py"
    spec = importlib.util.spec_from_file_location("deploy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_the_arena_images_may_change(rollout):
    old = {name: "old-" + name for name in rollout.KINDS}
    new = {name: "new-" + name for name in rollout.KINDS}
    text = "services:\n  other:\n    image: other:1\n" + "".join(
        f"  {name}:\n    image: {image}\n    environment:\n      MODE: release\n" for name, image in old.items()
    )
    changed = rollout.replacing(text, old, new)
    assert changed.startswith("services:\n  other:\n    image: other:1\n")
    assert rollout.replacing(changed, new, old) == text
    with pytest.raises(RuntimeError, match="concurrently"):
        rollout.replacing(changed, old, new)
    with pytest.raises(RuntimeError, match="Unexpected"):
        rollout.replacing(text + f"  {rollout.API}:\n    image: duplicate\n", old, new)


def test_route_change_is_conditional_on_the_host_and_current_revision(rollout):
    other = {"match": [{"host": ["elsewhere.invalid"]}], "handle": []}
    target = {"match": [{"host": [rollout.HOST]}], "handle": [
        {"handler": "reverse_proxy", "upstreams": [{"dial": rollout.MAIN}]}
    ]}
    servers = {"srv2": {"routes": [other, target]}}
    writes = []

    def request(path, body=None, etag=None):
        if body is not None:
            assert path == "srv2/routes/1" and etag == '"version"'
            writes.append(path)
            servers["srv2"]["routes"][1] = body
        else:
            assert path in ("", "srv2/routes/1")
            data = servers["srv2"]["routes"][1] if path else servers
            return 'HTTP/1.1 200 OK\r\nEtag: "version"\r\n\r\n' + json.dumps(data)

    rollout.caddy = request
    temp = "127.0.0.1:61000"
    rollout.route_to(rollout.MAIN, temp)
    with pytest.raises(RuntimeError, match="changed"):
        rollout.route_to(rollout.MAIN, temp)
    rollout.route_to(temp, rollout.MAIN)
    assert servers["srv2"]["routes"] == [other, target] and len(writes) == 2
    with pytest.raises(RuntimeError):
        rollout.route_to(rollout.MAIN, "outside.invalid:80")
    servers["srv2"]["routes"][1]["match"][0]["host"].append("elsewhere.invalid")
    with pytest.raises(RuntimeError):
        rollout.route_to(rollout.MAIN, temp)
    assert len(writes) == 2


def test_busy_site_never_starts_rollout(rollout):
    rollout.validate_services = Mock(return_value={})
    rollout.image_ids = Mock(return_value={})
    rollout.probe = rollout.route_to = Mock()
    rollout.idle = Mock(side_effect=TimeoutError("running jobs"))
    rollout.replace_images = rollout.up = rollout.warm = Mock()
    with pytest.raises(TimeoutError):
        rollout.deploy("revision", {}, {"previous": {}, "index": "digest", "images": {}, "before": {}})
    rollout.replace_images.assert_not_called()


def test_failed_container_creation_does_not_leave_a_missing_service(rollout):
    rollout.state = Mock(side_effect=rollout.sp.CalledProcessError(1, ["docker", "inspect"]))
    assert rollout.needs_restore(rollout.API, "old")
    rollout.state = Mock(return_value={"Image": "old", "State": {"Running": True, "Health": {"Status": "unhealthy"}}})
    assert rollout.needs_restore(rollout.API, "old")
    rollout.state.return_value["State"]["Health"]["Status"] = "healthy"
    assert not rollout.needs_restore(rollout.API, "old")


def test_only_reviewed_additive_migrations_can_cross_schema_versions(rollout, monkeypatch):
    a, b = rollout.TUTOR_BEFORE, rollout.TUTOR_AFTER
    assert not rollout.schema_plan(a, a, a)
    assert not rollout.schema_plan(b, b, b)
    assert rollout.schema_plan(a, a, b) == rollout.TUTOR_MIGRATION
    assert rollout.schema_plan(b, b, rollout.HISTORY_AFTER) == rollout.HISTORY_MIGRATION
    with pytest.raises(RuntimeError):
        rollout.schema_plan(a, a, rollout.HISTORY_AFTER)
    for revisions in [(b, a, b), (a, b, b), (b, b, a), (b, b, 'other (head)')]:
        with pytest.raises(RuntimeError):
            rollout.schema_plan(*revisions)
    monkeypatch.setattr(rollout, 'TUTOR_SHA256', 'changed')
    with pytest.raises(RuntimeError, match='migration changed'):
        rollout.schema_plan(a, a, b)


def test_tutor_upgrade_checks_rollback_image_and_rechecks_live_schema(rollout):
    old, new = rollout.TUTOR_BEFORE, rollout.TUTOR_AFTER
    fallback = {'tag': 'previous-with-migration', 'id': 'checked'}
    rollout.call = Mock(return_value='other')
    with pytest.raises(RuntimeError, match='Rollback image changed'):
        rollout.upgrade_schema('candidate', fallback)
    rollout.call = Mock(return_value='checked')
    rollout.alembic = Mock(side_effect=[new, old, new, old, old, new])
    with pytest.raises(RuntimeError, match='schema drift'):
        rollout.upgrade_schema('candidate', fallback)
    assert rollout.call.call_count == 1
    rollout.upgrade_schema('candidate', fallback)
    assert rollout.call.call_args.args[-4:] == ('candidate', 'alembic', 'upgrade', '0029_tutor_draft_mark')


@pytest.mark.parametrize('migration', [False, True])
def test_failed_switch_restores_previous_route_before_stopping_candidate(rollout, tmp_path, monkeypatch, migration):
    """Simulate a failed frontend restart after the proxy has switched."""
    previous = {s: "old-" + s for s in rollout.KINDS}
    tags = {s: "new-" + s for s in rollout.KINDS}
    staged = dict(previous=previous, index="digest", images=tags, before=previous)
    if migration:
        staged['schema_fallback'] = {'tag': 'compatible', 'id': 'sha256:compatible'}
        rollout.upgrade_schema = Mock()
        rollout.alembic = Mock(return_value=rollout.TUTOR_AFTER)
    active = [rollout.MAIN]
    candidate = "127.0.0.1:61000"
    actions = []
    rollout.COMPOSE = tmp_path / "compose"
    rollout.COMPOSE.write_text("test")
    rollout.values = Mock(return_value=tags)
    rollout.validate_services = Mock(return_value=previous)
    rollout.image_ids = Mock(return_value=tags)
    rollout.idle = rollout.probe = rollout.confirm_source = rollout.healthy = rollout.rotate_worker = Mock()
    monkeypatch.setattr(rollout.sp, "run", Mock(return_value=Mock(returncode=1)))
    rollout.replace_images = lambda old, new: actions.append(("images", new))
    rollout.warm = Mock(return_value=candidate)
    rollout.needs_restore = Mock(return_value=True)
    rollout.state = Mock(return_value={"State": {"Running": True}})
    rollout.read_route = Mock(return_value=({}, ""))
    rollout.arena_route = Mock(return_value=("", {}))
    rollout.dial_in = lambda route: {"dial": active[0]}

    def switch(expected, target=None):
        assert active[0] == expected
        if target:
            actions.append(("switch", target))
            active[0] = target

    def start(*services):
        assert active[0] == candidate
        if services == (rollout.WEB,):
            raise RuntimeError("failed restart")

    rollout.route_to = switch
    rollout.up = start
    rollout.cleanup = lambda names: actions.append(("cleanup", active[0]))
    with pytest.raises(RuntimeError, match="failed restart"):
        rollout.deploy("revision", tags, staged)
    expected = previous.copy()
    if migration:
        expected.update({rollout.API: 'compatible', rollout.MATCH: 'compatible'})
        rollout.upgrade_schema.assert_called_once()
        rollout.needs_restore.assert_any_call(rollout.API, 'sha256:compatible')
    assert actions == [("images", tags), ("switch", candidate), ("images", expected),
                       ("switch", rollout.MAIN), ("cleanup", rollout.MAIN)]
