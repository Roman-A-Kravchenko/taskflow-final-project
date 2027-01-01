"""Closed-loop HTTP sample with raw timings and concurrent Docker stats."""
import concurrent.futures
import math
import json
import subprocess as sp
import time
from client import call


def sql(query):
    return sp.check_output(["docker", "compose", "exec", "-T", "db", "psql", "-XAt",
                            "-v", "ON_ERROR_STOP=1", "-U", "taskflow", "-c", query], text=True).strip()


def sample(i):
    kind = (["search"] * 4 + ["list"] * 3 + ["stats"] * 2 + ["post"])[i % 10]
    start = time.perf_counter()
    code = "ok"
    try:
        if kind == "search":
            assert call(f"tasks?q=unit-{i % 9}&per_page=10")["total"] > 0
        elif kind == "list":
            assert len(call("tasks?per_page=10")["items"]) == 10
        elif kind == "stats":
            assert call("statistics")["total"] >= 3000
        else:
            call("tasks", "POST", {"title": "load"}, expected=201)
    except Exception as exc:
        code = repr(exc)
    return [kind, round((time.perf_counter()-start)*1000, 3), code]


def metrics(rows):
    xs = sorted(r[1] for r in rows)
    return dict(n=len(xs), errors=sum(r[2] != "ok" for r in rows),
                **{"p" + str(p): xs[math.ceil(p*len(xs)/100)-1] for p in (50, 95, 99)})


def level(n):
    stats = sp.Popen(["docker", "stats", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
                      *sp.check_output(["docker", "compose", "ps", "-q"], text=True).split()],
                     stdout=sp.PIPE, text=True)
    rows = []
    try:
        with concurrent.futures.ThreadPoolExecutor(n) as pool:
            start = time.perf_counter()
            while len(rows) < 200 or time.perf_counter()-start < 6:
                rows.extend(pool.map(sample, range(len(rows), len(rows)+100)))
                if time.perf_counter()-start > 40:
                    break
            seconds = time.perf_counter()-start
    finally:
        stats.terminate()
        resources = stats.communicate(timeout=10)[0]
    print(json.dumps(dict(clients=n, raw=rows)))
    print(resources)
    result = dict(clients=n, seconds=seconds, rps=len(rows)/seconds, all=metrics(rows),
                  search=metrics([r for r in rows if r[0] == "search"]))
    print("SUMMARY", json.dumps(result), flush=True)
    return (len(rows) >= 200 and result["rps"] >= 5 and not result["all"]["errors"]
            and result["all"]["p95"] <= 700 and result["search"]["p95"] <= 500 and bool(resources))


if __name__ == "__main__":
    assert __import__("os").environ["COMPOSE_PROJECT_NAME"].startswith("tflab")
    # Import an archive of cards and corresponding already materialized events.
    sql("""WITH cards AS (
        INSERT INTO tasks(id, owner, title, description, status, created_at, updated_at)
        SELECT gen_random_uuid(), 'alice', 'Practice unit-'||(i%10)||' item '||i,
        repeat('sample ',20), 'new', now()-i*interval '1 hour', now()-i*interval '1 hour'
        FROM generate_series(1,3000) i RETURNING *
    ), events AS (
        INSERT INTO outbox_events(id,owner,task_id,action,payload,created_at,sent_at)
        SELECT gen_random_uuid(), owner, id, 'created', jsonb_build_object('after',to_jsonb(cards)-'owner'),
            created_at, now() FROM cards RETURNING *
    )
    INSERT INTO history SELECT id, jsonb_build_object(
        'title',jsonb_build_array(NULL,payload->'after'->'title'),
        'description',jsonb_build_array(NULL,payload->'after'->'description'),
        'status',jsonb_build_array(NULL,'new')) FROM events""")
    print("initial", call("statistics"))
    assert all([level(n) for n in (1, 2, 4)])
