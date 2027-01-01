"""Recovery and failure experiments only on an ephemeral lab."""
import json
import os
import subprocess as sp
import time
import tempfile
from pathlib import Path
from urllib.error import HTTPError

from client import call, base, urlopen
from load import sql


def compose(*args):
    print("docker compose", *args, flush=True)
    sp.run(["docker", "compose", *args], check=True, timeout=60)


def wait(check, limit=45):
    start = time.monotonic()
    while time.monotonic() - start < limit:
        try:
            if check():
                return
        except (OSError, AssertionError, json.JSONDecodeError) as error:
            print("waiting", type(error).__name__)
        time.sleep(.25)
    raise TimeoutError(check)


def restart(service, op):
    start = time.monotonic()
    compose(op, service)
    wait(lambda: call(path) == control)
    elapsed = time.monotonic() - start
    print(service, "ready_s", elapsed, call(path))
    assert elapsed <= 45


def queue():
    wait(lambda: call("worker")["pending"] == 0)
    print("before", call("worker"))
    compose("stop", "-t", "2", "worker")
    start = time.monotonic()
    ids = {call("tasks", "POST", {"title": f"offline {i}"}, expected=201)["id"] for i in range(100)}
    wait(lambda: not call("worker", expected=503)["healthy"], 15)
    alarm = time.monotonic() - start
    state = call("worker", expected=503)
    print("alarm_s", alarm, state)
    assert alarm <= 15 and state["pending"] == 100 and state["oldest_s"] > 0
    start = time.monotonic()
    compose("start", "worker")
    wait(lambda: call("worker")["pending"] == 0)
    elapsed = time.monotonic() - start
    print("drain_s", elapsed, "events/s", 100/elapsed, call("worker"))
    query = """SELECT task_id, id, event_id FROM outbox_events LEFT JOIN history ON event_id=id
               WHERE task_id IN (""" + ",".join("'" + i + "'" for i in sorted(ids)) + ") ORDER BY task_id"
    print(query)
    result = sql(query)
    print(result)
    rows = [r.split("|") for r in result.splitlines()]
    assert len(rows) == len(ids) == len({r[2] for r in rows}) == 100
    assert {r[0] for r in rows} == ids and all(r[1] == r[2] for r in rows)
    assert elapsed <= 30
    print("lost=0 duplicates=0")
    with urlopen(base + "/health", timeout=5) as r:
        rid = r.headers["X-Request-ID"]
    logs = sp.check_output(["docker", "compose", "logs", "--tail", "20", "api"], text=True)
    print("X-Request-ID", rid, logs)
    assert rid in logs


def failure():
    restart("api", "restart")
    compose("stop", "db")
    print("DB stopped, 503", call(path, expected=503))
    try:
        urlopen(base + "/health", timeout=6)
    except HTTPError as exc:
        print("health", exc.code)
        assert exc.code == 503
    else:
        raise AssertionError("false readiness")
    restart("db", "start")
    wait(lambda: call("worker")["healthy"])
    compose("logs", "--tail", "12", "worker", "db")


def fingerprint(name):
    result = {}
    for table, key in [("tasks", "id"), ("outbox_events", "id"), ("history", "event_id")]:
        query = f"""SELECT count(*), md5(string_agg(to_jsonb(t)::text, E'\\n' ORDER BY {key}))
                    FROM {table} t"""
        value = sp.check_output(["docker", "compose", "exec", "-T", "db", "psql", "-XAt",
                                 "-U", "taskflow", "-d", name, "-c", query], text=True).strip()
        print(name, query, value)
        result[table] = value
    return result


def restore():
    wait(lambda: call("worker")["pending"] == 0)
    old = fingerprint("taskflow")
    expected = call(path + "/history")
    assert len(expected["items"]) == 1
    with tempfile.TemporaryDirectory() as folder:
        dump = Path(folder) / "snapshot.dump"
        snapshot = time.time()
        print("backup.sh", snapshot)
        sp.run(["bash", "scripts/backup.sh", dump], check=True)
        age = time.time() - snapshot
        print("dump bytes", dump.stat().st_size, "RPO upper_s", age)
        start = time.monotonic()
        target = "recovery_lab"
        sp.run(["bash", "scripts/restore.sh", dump, target], check=True)
        assert old == fingerprint(target)
        # Separate Flask process bound to the recovered DB, with a loopback HTTP listener.
        program = """
import os, json, base64, threading, urllib.request
from wsgiref.simple_server import make_server
from app.api import create_app
os.environ['DATABASE_URL'] = os.environ['DATABASE_URL'].rsplit('/',1)[0] + '/recovery_lab'
auth = base64.b64encode(('alice:' + os.environ['ALICE_PASSWORD']).encode()).decode()
with make_server('127.0.0.1', 0, create_app()) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for path in %r:
        url = f'http://127.0.0.1:{server.server_port}/api/{path}'
        req = urllib.request.Request(url, headers={'Authorization': 'Basic ' + auth})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
            print('response',json.dumps(json.load(r)))
    server.shutdown()
""" % [path, path + "/history"]
        out = sp.check_output(["docker", "compose", "exec", "-T", "api", "python", "-c", program], text=True)
        print(out)
        assert [json.loads(x[9:]) for x in out.splitlines() if x.startswith("response ")] == [control, expected]
        elapsed = time.monotonic()-start
        print("RTO_s", elapsed, "differences=0")
        assert elapsed <= 180 and age <= 300


if __name__ == "__main__":
    assert os.environ["COMPOSE_PROJECT_NAME"].startswith("tflab")
    control = call("tasks", "POST", {"title": "recovery control"}, expected=201)
    path = "tasks/" + control["id"]
    queue()
    failure()
    restore()
