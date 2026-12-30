"""GitHub-pinned, two-phase rollout for the Arena services in ZeonDeployment.

The host uses Python 3.8. No third-party dependencies or environment files are
needed here. Never print the output of docker inspect or compose config.
"""
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
ZEON = Path.cwd().parents[1]
COMPOSE = ZEON / 'compose.classroom.yaml'
API, WEB, MATCH = 'arena-backend-api', 'arena-frontend', 'arena-matchmaker-service'
WORKERS = {'arena-worker-service-2': 'worker-compose-2', 'arena-worker-service': 'worker-compose-1'}
KINDS = {API: 'api', MATCH: 'api', WEB: 'web', **dict.fromkeys(WORKERS, 'worker')}
LABEL = 'org.opencontainers.image.revision'
HOST = 'arena.geekclass.ru'
CADDY = 'zeon-caddy-1'
MAIN = '127.0.0.1:5151'
SOCKET = '/run/caddy-admin.sock'
PORT = re.compile(r'127\.0\.0\.1:[0-9]{2,5}')
IMAGES = re.compile(r'^(  (' + '|'.join(KINDS) + r'):\n    image: )(\S+)$', re.M)
HISTORY_AFTER = '0030_lobby_publications (head)'
HISTORY_MIGRATION = 'backend/alembic/versions/0030_lobby_publications.py'
HISTORY_SHA256 = '4fa65bd908827d90f537fd5f476fdc20a440164766078406d2c1469ab8bd79c3'
TUTOR_BEFORE = '0028_lobby_tutor_model (head)'
TUTOR_AFTER = '0029_tutor_draft_mark (head)'
TUTOR_MIGRATION = 'backend/alembic/versions/0029_tutor_draft_mark.py'
TUTOR_SHA256 = 'c257b2f077c669f478d27f4a5e72739d3e8344553dbb204b2774264889e94af8'


def check(valid, message):
    if not valid:
        raise RuntimeError(message)


def call(*args, data=None, cwd=None):
    return sp.check_output(args, cwd=cwd, input=data).decode().strip()


def compose(*args):
    return call('sudo', '-n', './zeon-compose', *args, cwd=ZEON)


def state(name):
    return json.loads(call('docker', 'inspect', '--type=container', name))[0]


def live(service):
    return 'zeon-' + service + '-1'


def execute(container, file, *args):
    result = call('docker', 'exec', '-i', container, 'python', '-', *args, data=(HERE / file).read_bytes())
    if result:
        print(result)


def values(text):
    pairs = [(m[2], m[3]) for m in IMAGES.finditer(text)]
    check(len(pairs) == len(KINDS) and set(dict(pairs)) == set(KINDS), 'Unexpected compose image definitions')
    return dict(pairs)


def replacing(text, before, after):
    check(values(text) == before, 'Arena images changed concurrently')
    out = IMAGES.sub(lambda m: m[1] + after[m[2]], text)
    check(values(out) == after, 'Invalid image replacement')
    check(IMAGES.sub(lambda m: m[1] + before[m[2]], out) == text, 'Unexpected compose difference')
    return out


def replace_images(before, after):
    info, text = COMPOSE.stat(), COMPOSE.read_text()
    out = replacing(text, before, after)
    with tempfile.NamedTemporaryFile(mode='w', dir=ZEON, prefix='.arena-', delete=False) as fp:
        fp.write(out)
        fp.flush()
        os.fchmod(fp.fileno(), stat.S_IMODE(info.st_mode))
        os.fsync(fp.fileno())
    try:
        check(COMPOSE.stat().st_ino == info.st_ino and COMPOSE.read_text() == text, 'Concurrent write')
        os.replace(fp.name, COMPOSE)
    finally:
        Path(fp.name).unlink(missing_ok=True)


def healthy_instance(current):
    state_data = current["State"]
    return state_data["Running"] and state_data.get("Health", {}).get("Status", "healthy") == "healthy"


def needs_restore(service, previous_id):
    try:
        current = state(live(service))
    except sp.CalledProcessError:
        # Compose may have removed the old container before a failed create.
        return True
    return current['Image'] != previous_id or not healthy_instance(current)


def validate_services(images, revision=None):
    check(values(COMPOSE.read_text()) == images, 'Unexpected Arena images in compose')
    definitions = json.loads(compose('config', '--format', 'json', *KINDS))['services']
    ids = {}
    for service, image in images.items():
        spec, current = definitions[service], state(live(service))
        config = current['Config']
        check(healthy_instance(current), service + ' is not healthy')
        check(spec['image'] == config['Image'] == image, 'Live image drift for ' + service)
        env = dict(row.split('=', 1) for row in config['Env'])
        check(all(env.get(k) == v for k, v in spec.get('environment', {}).items()), 'Environment drift for ' + service)
        check(current['Image'] == call('docker', 'image', 'inspect', '--format', '{{.Id}}', image), 'Tag drift')
        if revision:
            check(config['Labels'].get(LABEL) == revision, 'Incorrect SHA for ' + service)
            print(service, revision, current['Image'][:19])
        ids[service] = current['Image']
    return ids


def caddy(path, body=None, etag=None):
    command = ['docker', 'exec', '-i', CADDY, 'curl', '--max-time', '20', '-fsS',
               '--unix-socket', SOCKET, 'http://localhost/config/apps/http/servers/' + path]
    if body is None:
        return call(*command, '-i')
    return call(*command, '-X', 'PATCH', '-H', 'Content-Type: application/json',
                '-H', 'If-Match: ' + etag, '--data-binary', '@-', data=json.dumps(body).encode())


def read_route(path=''):
    headers, body = caddy(path).split('\r\n\r\n', 1)
    return json.loads(body), re.search(r'(?im)^etag:\s*([^\r\n]+)', headers)[1]


def arena_route(servers):
    routes = [(name + '/routes/' + str(i), route) for name, server in servers.items()
              for i, route in enumerate(server.get('routes', [])) if route.get('match') == [{'host': [HOST]}]]
    check(len(routes) == 1, 'Expected exactly one Arena host route')
    return routes[0]


def dial_in(route):
    check(route.get('match') == [{'host': [HOST]}], 'Unexpected host route')
    def upstreams(tree):
        if isinstance(tree, dict):
            if tree.get('handler') == 'reverse_proxy':
                yield from tree.get('upstreams', [])
            for part in tree.values():
                yield from upstreams(part)
        if isinstance(tree, list):
            for part in tree:
                yield from upstreams(part)
    candidates = list(upstreams(route))
    check(len(candidates) == 1 and PORT.fullmatch(candidates[0].get('dial', '')), 'Unexpected Arena upstream')
    return candidates[0]


def route_to(expected, target=None):
    path, _ = arena_route(read_route()[0])
    route, etag = read_route(path)
    upstream = dial_in(route)
    check(upstream['dial'] == expected, 'Arena proxy address changed concurrently')
    if target:
        check(PORT.fullmatch(target) and MAIN in (expected, target), 'Invalid switch')
        upstream['dial'] = target
        # The ETag checks the entire Arena host route, including the host matcher.
        # No Caddyfile, global config or other site's route is written.
        caddy(path, route, etag)
        check(read_route(path)[0] == route, 'Proxy did not apply the requested route')
        print('Arena traffic:', expected, '->', target)


def probe(address=MAIN, expected=None, *, public=False):
    base = ['curl', '--max-time', '8', '-fsS']
    if public:
        base += ['--resolve', HOST + ':443:127.0.0.1']
    url = 'https://' + HOST if public else 'http://' + address
    def fetch(path):
        return sp.check_output([*base, url + path])
    check(json.loads(fetch('/api/v1/health'))['status'] == 'ok', 'Health check failed')
    json.loads(fetch('/api/v1/auth/options'))
    page = fetch('/')
    entry = re.search(rb'src="(/assets/[A-Za-z0-9_.-]+\.js)"', page)[1].decode()
    check(len(fetch(entry)) > 1000, 'Missing frontend script')
    if expected:
        check(hashlib.sha256(page).hexdigest() == expected, 'Unexpected frontend content')
        check(json.loads(fetch('/api/v1/public/games/presentation')), 'No presentation data')
    return entry


def wait_for(checker, timeout=100):
    end = time.monotonic() + timeout
    while True:
        try:
            return checker()
        except (RuntimeError, sp.CalledProcessError, ValueError):
            if time.monotonic() >= end:
                raise
            time.sleep(1)


def confirm_source(revision):
    remote = call('git', '-C', 'github.git', 'ls-remote', '--exit-code', 'origin', 'refs/heads/master').split()[0]
    check(remote == revision, 'origin/master has moved; stage the new SHA')


def image_ids(tags, revision):
    ids = {}
    for name in set(tags.values()):
        image = json.loads(call('docker', 'image', 'inspect', name))[0]
        check(image['Config']['Labels'][LABEL] == revision, 'Image revision mismatch')
        ids[name] = image['Id']
    return ids


def build(revision, tags, previous):
    def image(kind, name, dockerfile, *options):
        print('Building', name)
        with open('build-' + kind + '.log', 'wb') as log:
            sp.run(['docker', 'build', '--progress', 'plain', '--label', LABEL + '=' + revision,
                    '--label', 'org.opencontainers.image.source=https://github.com/roctbb/ai-game-engine',
                    '-f', dockerfile, '-t', name, *options, SOURCE],
                   env={**os.environ, 'DOCKER_BUILDKIT': '1'}, stdout=log, stderr=sp.STDOUT, check=True)
    image('api', tags[API], SOURCE / 'backend/Dockerfile')
    image('worker', tags[next(iter(WORKERS))], SOURCE / 'services/worker/Dockerfile')
    image('web', tags[WEB] + '-base', SOURCE / 'frontend/Dockerfile')
    image('assets', tags[WEB], HERE / 'compat.Dockerfile', '--build-arg', 'PREVIOUS=' + previous,
          '--build-arg', 'CURRENT=' + tags[WEB] + '-base')


def schema_plan(current, running, target):
    check(current == running, 'Production schema drift')
    if running == target:
        return False
    plan = {
        (TUTOR_BEFORE, TUTOR_AFTER): (TUTOR_MIGRATION, TUTOR_SHA256),
        (TUTOR_AFTER, HISTORY_AFTER): (HISTORY_MIGRATION, HISTORY_SHA256),
    }.get((running, target))
    check(plan, 'Schema changes need a separately reviewed migration')
    migration, digest = plan
    check(hashlib.sha256((SOURCE / migration).read_bytes()).hexdigest() == digest,
          'The reviewed migration changed')
    return migration


def alembic(name, command):
    return call('docker', 'exec', name, 'alembic', command)


def schema_fallback(previous_api, target_api, network, migration, heads):
    # An unmodified old entrypoint cannot resolve a newer alembic_version.
    # Keep the old application with just the extra migration for rollback.
    name = target_api + '-rollback'
    recipe = f'FROM {previous_api}\nCOPY {migration} /app/alembic/versions/\n'
    with open('build-rollback.log', 'wb') as log:
        sp.run(['docker', 'build', '--network', 'none', '-f', '-', '-t', name, SOURCE],
               input=recipe.encode(), stdout=log, stderr=sp.STDOUT, check=True)
    test = ['docker', 'run', '--rm', '--network', network, '-e', 'DB_HOST=postgres',
            '-e', 'DB_NAME=arena_check', '-e', 'DB_USER=postgres', '-e', 'DB_PASSWORD',
            '--entrypoint', 'alembic', name]
    call(*test, 'upgrade', 'head')
    check(call(*test, 'current') == heads, 'Rollback image cannot read the upgraded schema')
    return {'tag': name, 'id': call('docker', 'image', 'inspect', '-f', '{{.Id}}', name)}


def isolated_checks(tags, previous_script, previous_api):
    # No production volumes, published ports, external connections or application credentials.
    name = 'arena-check-' + secrets.token_hex(6)
    network = call('docker', 'network', 'create', '--internal', name)
    containers = []
    password = secrets.token_hex(18)
    def start(kind, *args):
        container = call('docker', 'run', '--detach', '--network', network, '--network-alias', kind,
                         '--cpus=1', '--memory=640m', '--name', name + '-' + kind, *args)
        containers.append(container)
        return container
    try:
        # Keep the temporary password out of command lines and logs.
        os.environ['POSTGRES_PASSWORD'] = os.environ['DB_PASSWORD'] = password
        pg = start('postgres', '--tmpfs', '/var/lib/postgresql/data:rw,size=256m',
                   '-e', 'POSTGRES_PASSWORD', '-e', 'POSTGRES_DB=arena_check', 'postgres:16-alpine')
        start('redis', 'redis:7-alpine', 'redis-server', '--save', '', '--appendonly', 'no')
        wait_for(lambda: call('docker', 'exec', pg, 'pg_isready', '-q', '-U', 'postgres', '-d', 'arena_check'))
        api = start('api', '--network-alias', 'backend-api', '--tmpfs', '/app/game-packages:rw,size=128m',
                    '-e', 'DB_HOST=postgres', '-e', 'DB_NAME=arena_check', '-e', 'DB_USER=postgres', '-e', 'DB_PASSWORD',
                    '-e', 'REDIS_URL=redis://redis:6379/0', '-e', 'CORE_REPOSITORY_BACKEND=sqlalchemy',
                    '-e', 'EXECUTION_REPOSITORY_BACKEND=sqlalchemy', '-e', 'SESSION_REPOSITORY_BACKEND=sqlalchemy',
                    '-e', 'GAMES_ROOT=/app/games', '-e', 'GAME_PACKAGES_ROOT=/app/game-packages',
                    '-e', 'BACKEND_WORKERS=1', '-e', 'TRAINING_LOBBY_AUTO_MATCHMAKING_ENABLED=false', tags[API])
        web = start('web', tags[WEB])
        wait_for(lambda: call('docker', 'exec', api, 'curl', '--max-time', '3', '-fs', 'http://web/api/v1/health'))
        execute(api, 'smoke.py', previous_script)
        heads = alembic(api, 'heads')
        check(alembic(api, 'current') == heads, 'Isolated schema drift')
        migrate = schema_plan(alembic(live(API), 'current'), alembic(live(API), 'heads'), heads)
        fallback = schema_fallback(previous_api, tags[API], network, migrate, heads) if migrate else None
        call('docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'python', tags[next(iter(WORKERS))],
             '-c', 'import worker_service.main, worker_service.isolated_runtime')
        digest = call('docker', 'exec', web, 'sha256sum', '/usr/share/nginx/html/index.html').split()[0]
        return digest, fallback
    finally:
        for var in ['POSTGRES_PASSWORD', 'DB_PASSWORD']:
            os.environ.pop(var, None)
        for container in reversed(containers):
            sp.run(['docker', 'rm', '-fv', container], stdout=sp.DEVNULL)
        call('docker', 'network', 'rm', network)


def up(*services):
    compose('up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--timeout', '28',
            '--wait', '--wait-timeout', '160', *services)


def rotate_worker(service, worker, image):
    name = live(service)
    if state(name)['Config']['Image'] == image:
        return
    print('Draining', service)
    execute(name, 'worker.py', worker, 'drain')
    try:
        execute(live(API), 'idle.py', worker, 'draining')
        up(service)
        check(state(name)['Config']['Image'] == image, 'Unexpected worker image')
    finally:
        # Do not strand a worker if the idle check times out.
        wait_for(lambda: execute(name, 'worker.py', worker, 'resume'), timeout=30)
    execute(live(API), 'idle.py', worker, 'online')


def warm(tags, names, expected):
    api, web = names
    # Lifespan off prevents duplicate background tasks and automatic matchmaking.
    compose('run', '--no-deps', '--detach', '--rm', '--pull', 'never', '--no-TTY', '--name', api,
            '-e', 'CORE_REPOSITORY_AUTO_CREATE_TABLES=false', '-e', 'EXECUTION_REPOSITORY_AUTO_CREATE_TABLES=false',
            '-e', 'SESSION_REPOSITORY_AUTO_CREATE_TABLES=false',
            '--entrypoint', 'uvicorn', API, 'app.main:app', '--app-dir', 'src', '--host', '0.0.0.0',
            '--port', '8000', '--workers', '1', '--no-access-log', '--lifespan', 'off')
    instance = state(api)
    check(instance['Config']['Image'] == tags[API] and not instance['HostConfig']['PortBindings'], 'Bad warm API')
    networks = instance['NetworkSettings']['Networks']
    check(all('backend-api' not in (net.get('Aliases') or []) for net in networks.values()), 'Live API alias')
    shared = set(networks) & set(state(live(WEB))['NetworkSettings']['Networks'])
    check(len(shared) == 1, 'Expected one shared API/web network')
    call('docker', 'run', '--rm', '-d', '--name', web, '--network', shared.pop(), '-p', '127.0.0.1::80', tags[WEB])
    # Override only the disposable container's proxy. Permanent nginx config stays untouched.
    config = '/etc/nginx/conf.d/default.conf'
    call('docker', 'exec', web, 'sed', '-i', 's/backend-api:8000;/' + api + ':8000;/', config)
    call('docker', 'exec', web, 'grep', '-q', api + ':8000;', config)
    call('docker', 'exec', web, 'nginx', '-t')
    call('docker', 'exec', web, 'nginx', '-s', 'reload')
    target = call('docker', 'port', web, '80/tcp')
    check(PORT.fullmatch(target), 'Unexpected temporary port')
    wait_for(lambda: probe(target, expected))
    wait_for(lambda: healthy(api))
    print('Warm API and web ready', target)
    return target


def healthy(name):
    check(state(name)['State']['Health']['Status'] == 'healthy', 'Health check failed: ' + name)
    return True


def cleanup(names):
    for name in reversed(names):
        if not sp.run(['docker', 'inspect', '--type=container', name], stderr=sp.DEVNULL, stdout=sp.DEVNULL).returncode:
            call('docker', 'stop', '--time', '35', name)


def idle():
    execute(live(API), 'idle.py')


def upgrade_schema(candidate, fallback):
    check(call('docker', 'image', 'inspect', '-f', '{{.Id}}', fallback['tag']) == fallback['id'],
          'Rollback image changed')
    current, running = alembic(live(API), 'current'), alembic(live(API), 'heads')
    target = alembic(candidate, 'heads')
    check(schema_plan(current, running, target), 'Unexpected migration state')
    print('Applying reviewed migration before switching traffic', target)
    call('docker', 'exec', '-e', 'PGOPTIONS=-c lock_timeout=3s -c statement_timeout=20s',
         candidate, 'alembic', 'upgrade', target.split()[0])


def deploy(revision, tags, staged):
    previous, expected = staged['previous'], staged['index']
    check(staged['before'] == validate_services(previous), 'Production changed after staging')
    check(image_ids(tags, revision) == staged['images'], 'Staged images have been replaced')
    route_to(MAIN)
    probe(public=True)
    idle()
    confirm_source(revision)
    names = ['arena-candidate-' + revision[:12] + '-' + kind for kind in ('api', 'web')]
    for name in names:
        check(sp.run(['docker', 'inspect', '--type=container', name], stderr=sp.DEVNULL,
                     stdout=sp.DEVNULL).returncode == 1, 'Another candidate is present')
    temporary = None
    before = staged['before'].copy()
    replace_images(previous, tags)
    try:
        temporary = warm(tags, names, expected)
        for service, worker in WORKERS.items():
            rotate_worker(service, worker, tags[service])
        idle()
        confirm_source(revision)
        check(values(COMPOSE.read_text()) == tags, 'Compose changed during rollout')
        probe(temporary, expected)
        if staged.get('schema_fallback'):
            fallback = staged['schema_fallback']
            upgrade_schema(names[0], fallback)
            # Keep the additional schema and data even on rollback.
            previous = {**previous, API: fallback['tag'], MATCH: fallback['tag']}
            before.update({API: fallback['id'], MATCH: fallback['id']})
            check(alembic(names[0], 'current') == alembic(names[0], 'heads'), 'Migration incomplete')
        route_to(MAIN, temporary)
        probe(expected=expected, public=True)
        idle()
        up(API, MATCH)
        healthy(live(API))
        idle()
        up(WEB)
        wait_for(lambda: probe(expected=expected))
        validate_services(tags, revision)
        route_to(temporary, MAIN)
        probe(expected=expected, public=True)
    except BaseException:
        print('Rollout interrupted. Attempting to restore the previous release.', file=sys.stderr)
        # Inspect the actual route even if a response was lost after PATCH.
        # If rollback itself fails, do not stop the candidate serving the site.
        active = dial_in(arena_route(read_route()[0])[1])['dial']
        check(active == MAIN or active == temporary, 'Concurrent proxy change; leaving candidate alive')
        replace_images(tags, previous)
        changed = [s for s in (API, MATCH, WEB) if needs_restore(s, before[s])]
        if changed:
            if active == MAIN:
                probe(temporary, expected)
                route_to(MAIN, temporary)
                active = temporary
            up(*changed)
        wait_for(probe)
        if active != MAIN:
            route_to(active, MAIN)
        probe(public=True)
        for service, worker in WORKERS.items():
            try:
                running = healthy_instance(state(live(service)))
            except sp.CalledProcessError:
                running = False
            if running:
                rotate_worker(service, worker, previous[service])
            else:
                up(service)
                execute(live(service), 'worker.py', worker, 'resume')
                execute(live(API), 'idle.py', worker, 'online')
        validate_services(previous)
        cleanup(names)
        raise
    cleanup(names)


def main(action):
    revision = Path('revision').read_text().strip()
    check(re.fullmatch('[a-f0-9]{40}', revision), 'Expected a full SHA')
    tags = {service: 'zeon-winter/arena-' + kind + ':gh-' + revision[:12] for service, kind in KINDS.items()}
    manifest = Path('verified.json')
    if action == '--stage':
        confirm_source(revision)
        previous = values(COMPOSE.read_text())
        check(previous != tags, 'Already deployed; run --verify')
        before = validate_services(previous)
        route_to(MAIN)
        probe(public=True)
        previous_script = probe()
        build(revision, tags, previous[WEB])
        digest, fallback = isolated_checks(tags, previous_script, previous[API])
        confirm_source(revision)
        check(before == validate_services(previous), 'Live service changed during staging')
        manifest.write_text(json.dumps(dict(revision=revision, previous=previous, before=before, index=digest,
                                            images=image_ids(tags, revision), schema_fallback=fallback), indent=2))
        print('Ready to deploy', revision)
        return
    staged = json.loads(manifest.read_text())
    check(staged['revision'] == revision, 'Different SHA was staged')
    if action == '--deploy':
        deploy(revision, tags, staged)
    else:
        check(action == '--verify', 'Unknown action')
    check(image_ids(tags, revision) == staged['images'], 'Image mismatch')
    validate_services(tags, revision)
    check(alembic(live(API), 'current') == alembic(live(API), 'heads'), 'Live schema drift')
    route_to(MAIN)
    probe(expected=staged['index'])
    probe(expected=staged['index'], public=True)
    print('Verified', revision)


if __name__ == '__main__':
    main(sys.argv[1])
