"""Run only on the private staging network with disposable storage."""
import json
import re
import sys
import urllib.request
from pathlib import Path

from game_catalog.infrastructure.manifest_loader import load_game_manifests, retired_games

def get(path, body=None, user=None):
    request = urllib.request.Request(
        "http://web" + path, data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type': 'application/json', **({'X-Session-Id': user} if user else {})},
    )
    with urllib.request.urlopen(request, timeout=15) as result:
        return result.read()


def api(path, body=None, user=None):
    return json.loads(get('/api/v1' + path, body, user))


assert api('/health')['status'] == 'ok'
entry = re.search(r'src="(/assets/[^"]+\.js)"', get('/lobbies').decode())[1]
for script in {entry, sys.argv[1]}:
    assert len(get(script)) > 1000 and not get(script).startswith(b'<!')
assert b'<svg' in get('/arena-bot.svg')
profiles = api('/public/games/presentation')
staff, student = [api('/auth/dev-login', {'role': role, 'nickname': role})['session_id']
                  for role in ('admin', 'student')]
games = api('/games', user=staff)
root = Path('/app/games')
packages = {game.id: game for game in load_game_manifests(root, strict=True)
            if game.id not in retired_games(root)}
assert packages and set(profiles) == set(packages) == {game['slug'] for game in games}
total = 0
for game in games:
    gid, slug = game['game_id'], game['slug']
    manifest = packages[slug]
    samples = api('/games/' + gid + '/templates', user=student)['templates']
    assert len(samples) == len(manifest.slots) and all(t['title'] for t in samples)
    total += len(samples)
    if manifest.team_play:
        version = next(v for v in game['versions'] if v['version_id'] == game['active_version_id'])
        assert version['team_play']['frame_ms'] == manifest.team_play.frame_ms
    assert profiles[slug]['rendererEntry'] == manifest.renderer_entrypoint
print('Staged admin/student catalog:', len(games), 'games,', total, 'templates. SPA:', entry)
