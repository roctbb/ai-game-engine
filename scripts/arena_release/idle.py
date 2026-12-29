"""Run inside the API container. Never read or log player code or account data."""
import sys
import time

import sqlalchemy as sa
from arena_tutor.history import JOB_LIFETIME_SECONDS
from shared.db.session import create_sqlalchemy_engine

engine = create_sqlalchemy_engine()
worker, target = sys.argv[1:] if len(sys.argv) > 1 else ('', '')
deadline = time.monotonic() + 180
good = 0
with engine.connect() as con:
    con.execute(sa.text("SET TRANSACTION READ ONLY"))
    start = con.scalar(sa.text('select clock_timestamp()'))
while time.monotonic() < deadline:
    with engine.connect() as con:
        con.execute(sa.text("SET TRANSACTION READ ONLY"))
        con.execute(sa.text("SET LOCAL statement_timeout = '4s'"))
        pending = 0
        for table in ('execution_runs', 'execution_match_executions'):
            where = "status IN ('running','queued')" + (" AND worker_id=:worker" if worker else "")
            pending += con.scalar(sa.text(f"SELECT count(*) FROM {table} WHERE {where}"), {'worker': worker})
        if worker:
            status, heartbeat = con.execute(sa.text(
                'SELECT status,last_heartbeat_at FROM execution_workers WHERE worker_id=:worker'
            ), {'worker': worker}).one()
            assert status == target, (worker, status, target)
            ready = heartbeat and heartbeat > start and (target == 'online' or not pending)
        else:
            jobs = con.scalar(sa.text(
                'SELECT count(*) FROM arena_tutor_jobs WHERE started > EXTRACT(EPOCH FROM now()) - :life'
            ), {'life': JOB_LIFETIME_SECONDS})
            ready = pending + jobs == 0
            if not ready and good == 0:
                print('Waiting for runs/matches:', pending, 'and tutor jobs:', jobs, flush=True)
    good = good + 1 if ready else 0
    if good >= (1 if target == 'online' else 3):
        break
    time.sleep(1)
else:
    raise TimeoutError(worker or 'Busy Arena')
