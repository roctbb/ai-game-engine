"""Run inside an Arena worker. Reuse its configured, authenticated service client."""
import sys

import httpx
from worker_service.main import settings, _headers_for_request

worker, mode = sys.argv[1:]
assert settings.worker_id == worker
url = settings.backend_api_url.rstrip('/') + '/internal/workers'
response = httpx.get(url, headers=_headers_for_request(url), timeout=10)
response.raise_for_status()
workers = {w['worker_id']: w['status'] for w in response.json()}
if mode == 'drain':
    assert workers[worker] == 'online'
    assert any(state == 'online' for key, state in workers.items() if key != worker)
    target = 'draining'
elif mode == 'resume':
    assert workers[worker] in ('draining', 'online')
    target = 'online'
else:
    raise ValueError(mode)
if workers[worker] != target:
    url += '/' + worker + '/status'
    response = httpx.patch(url, headers=_headers_for_request(url), json={'status': target}, timeout=10)
    response.raise_for_status()
    assert response.json()['status'] == target and response.json()['worker_id'] == worker
print(worker, target)
