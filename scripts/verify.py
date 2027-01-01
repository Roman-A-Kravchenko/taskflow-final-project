"""Recompute the acceptance checks from the submitted raw output (no Docker)."""
from ast import literal_eval
from collections import Counter
import json
import math
from pathlib import Path
import re
import runpy
import subprocess as sp


def decimal(value, digits=3):
    return f"{value:.{digits}f}".replace(".", ",")


def verify_load(data, report=None, first=False):
    """Check the prescribed mix, timings, resource peaks and corresponding table rows."""
    assert literal_eval(data.splitlines()[0].removeprefix("initial "))["total"] == 3000
    levels = []
    chunks = re.split(r'^{"clients": ', data, flags=re.M)
    assert len(chunks) == 4
    for n, chunk in zip((1, 2, 4), chunks[1:]):
        line, rest = chunk.split("\n", 1)
        raw = json.loads('{"clients": ' + line)
        stats, summary = rest.split("SUMMARY ")
        result = json.loads(summary)
        assert raw["clients"] == result["clients"] == n
        rows = raw["raw"]
        assert len(rows) >= 200 and len(rows) % 10 == 0
        assert all(ms >= 0 and code == "ok" for _, ms, code in rows)
        k = len(rows)//10
        assert Counter(r[0] for r in rows) == dict(search=4*k, list=3*k, stats=2*k, post=k)
        assert result["seconds"] >= 6 and result["rps"] == len(rows)/result["seconds"] >= 5
        cells = [str(n), decimal(result["seconds"]), str(len(rows)), decimal(result["rps"], 2)]
        if first:
            cells[2] += f" / {4*k}"
            cells.append("0")
        for key, limit in (("all", 700), ("search", 500)):
            sample = sorted(ms for op, ms, _ in rows if key == "all" or op == key)
            assert result[key]["n"] == len(sample) and result[key]["errors"] == 0
            values = [sample[math.ceil(len(sample)*p/100)-1] for p in (50, 95, 99)]
            assert values == [result[key][p] for p in ("p50", "p95", "p99")]
            assert values[1] <= limit
            cells.append(" / ".join(map(decimal, values)))
        peaks = []
        for service in ("api", "db", "worker"):
            readings = re.findall(rf"-{service}-1 ([\d.]+)% ([\d.]+)MiB", stats)
            assert readings, service
            peaks.append(" / ".join(decimal(max(map(float, xs)), 2) for xs in zip(*readings)))
        if report is not None:
            if first:
                assert "|" + "|".join([str(n)] + peaks) + "|" in report
            else:
                cells.extend(peaks)
            assert "|" + "|".join(cells) + "|" in report, cells
        levels.append(result)
    print("load", [(x["clients"], x["all"]["n"], x["all"]["p95"]) for x in levels])
    return levels


def verify_mutations(data):
    cases = runpy.run_path("tests/mutations.py")["cases"]
    blocks = re.split(r"^(\w+) PASS -> FAIL -> PASS\n", data, flags=re.M)
    assert blocks[1::2] == list(cases) and not blocks[-1].strip()
    for name, section in zip(cases, blocks[::2]):
        marker = cases[name][-1]
        stages = re.findall(r"^\d{4}-\S+ (before|removed|restored) (.+)$", section, re.M)
        assert [x[0] for x in stages] == ["before", "removed", "restored"]
        assert len({x[1] for x in stages}) == 1
        assert re.findall(r"^ exit= (\d+)$", section, re.M) == ["0", "1", "0"], name
        assert re.findall(r"^(OK|FAILED.*)$", section, re.M) == ["OK", "FAILED (failures=1)", "OK"]
        failure = section.split(" removed ")[1].split(" restored ")[0]
        assert "AssertionError: " + marker in failure and "ERROR:" not in section, name
        method = stages[0][1].split(".")[-1]
        assert "FAIL: " + method + " " in failure
        if marker != "Invalid not raised":
            assert method == "test_" + name
    print("mutation triples with matching assertion", len(cases))


def verify_drill(data, posts):
    def value(pattern):
        return float(re.search(pattern + r" ([0-9.]+)", data)[1])

    alarm, drain = value("alarm_s"), value("drain_s")
    assert 0 < alarm <= 15 and 0 < drain <= 30
    assert value("events/s") == 100/drain
    states = [literal_eval(line[line.index("{"):]) for line in data.splitlines()
              if line.startswith(("before {", "alarm_s ", "drain_s "))]
    assert [(s["healthy"], s["pending"]) for s in states] == [(True, 0), (False, 100), (True, 0)]
    assert states[1]["lag_s"] > 5 and states[1]["oldest_s"] > 0
    ids = literal_eval(re.search(r"WHERE task_id IN (\(.+\)) ORDER BY", data)[1])
    rows = re.findall(r"^([a-f0-9-]{36})\|([a-f0-9-]{36})\|([a-f0-9-]{36})$", data, re.M)
    assert len(ids) == len(set(ids)) == len(rows) == len({r[1] for r in rows}) == 100
    assert sorted(ids) == sorted(r[0] for r in rows) and all(e == h for _, e, h in rows)
    rid = re.search(r"X-Request-ID (\S+)", data)[1]
    assert f'"request_id": "{rid}", "route": "/health"' in data
    assert "DB stopped, 503" in data and "health 503" in data
    assert all(0 < value(service + " ready_s") <= 45 for service in ("api", "db"))
    cards = [literal_eval(s) for s in re.findall(r"^\w+ ready_s [\d.]+ (.+)$", data, re.M)]
    assert len(cards) == 2 and cards[0] == cards[1]
    tables = re.findall(r"FROM (\w+) t (\d+)\|([0-9a-f]{32})$", data, re.M)
    assert len(tables) == 6 and tables[:3] == tables[3:]
    # Two deleted scenario cards, six events, one control and 100 offline writes.
    count = 3000 + posts + 101
    assert [(t, int(n)) for t, n, _ in tables[:3]] == [
        ("tasks", count), ("outbox_events", count+6), ("history", count+6)]
    assert value("dump bytes") > 0 and 0 <= value("RPO upper_s") <= 300
    assert 0 < value("RTO_s") <= 180 and "differences=0" in data
    task, history = [json.loads(s) for s in re.findall(r"^response (.+)$", data, re.M)]
    assert task == cards[0] and history["total"] == 1 and history["pending"] == 0
    assert history["items"][0]["payload"]["after"] == task
    print("verified 100 event IDs, restarts, backup, SQL and HTTP", count, count+6)


def verify_links():
    count = 0
    for doc in [*Path(".").glob("*.md"), Path("evidence/README.md")]:
        for target in re.findall(r'\]\(([^)]+)\)', doc.read_text()):
            if target.startswith("https://"):
                continue
            path, _, anchor = target.partition("#")
            file = doc.parent / path if path else doc
            assert file.exists(), (doc, target)
            if anchor:
                headings = re.findall(r"^#+ (.+)$", file.read_text(), re.M)
                assert anchor in [h.lower().replace(" ", "-") for h in headings], (doc, target)
            count += 1
    print("relative links", count)


def verify_run(root, report=None):
    index = (root / "index.txt").read_text()
    steps = re.findall(r"^\S+ (\w+) exit=(\d+)$", index, re.M)
    assert steps == [(s, "0") for s in "start ps tests scenario mutations load drill audit".split()]
    sha = index.splitlines()[0]
    sp.run(["git", "diff", "--exit-code", sha, "--", "app", "static", "worker.py", "wsgi.py",
            "migrations", "requirements.txt", "Dockerfile", "docker-compose.yml", "tests",
            "scripts/load.py", "scripts/drill.py", "scripts/client.py", "scripts/backup.sh",
            "scripts/restore.sh", "scripts/check_history.py"], check=True)
    tests = (root / "tests.txt").read_text()
    assert "Ran 27 tests" in tests and tests.rstrip().endswith("OK")
    assert "deliveries=2, history rows= 1" in tests
    assert re.search(r"race \[\(200, '\w+'\), \(412, '\w+'\)\]", tests)
    assert "created, updated, deleted" in (root / "scenario.txt").read_text()
    levels = verify_load((root / "load.txt").read_text(), report)
    verify_mutations((root / "mutations.txt").read_text())
    verify_drill((root / "drill.txt").read_text(), sum(x["all"]["n"]//10 for x in levels))
    audit = (root / "audit.txt").read_text()
    packages = json.loads(audit[audit.index("\n[")+1:])
    assert "hits []" in audit and packages and not any(p["active"] for p in packages)
    if report is not None:
        assert f"{len(packages)} пакетов" in report
    print("packages", len(packages), "run", sha)


if __name__ == "__main__":
    import sys
    if not __debug__:
        sys.exit("Run without -O or PYTHONOPTIMIZE")
    verify_links()
    report = Path("REPORT.md").read_text()
    verify_load(Path("evidence/first/load.txt").read_text(), report, first=True)
    verify_run(Path("evidence/final"), report)
    if len(sys.argv) > 1:
        verify_run(Path(sys.argv[1]))
    control = Path("evidence/control.txt").read_text()
    starts = re.findall(r"^ready_s ([0-9.]+)", control, re.M)
    assert len(starts) == 2 and max(map(float, starts)) <= 180
    assert "PASS history" in control and "Ran 27 tests" in control and control.endswith("exit=0\n")
    aux = Path("evidence/aux.txt").read_text()
    assert re.findall(r"^ +exit= (\d+)$", aux, re.M) == ["0", "1", "0"] * 2
    assert "hits ['sample']" in aux and aux.count("error create / escaping / date") == 2
    owners = Path("evidence/owners.txt").read_text()
    assert owners.endswith("exit=0\n") and "PASS two owners" in owners
    for user in ("alice", "bob"):
        for verb in ("GET", "PATCH", "DELETE"):
            assert re.search(rf"^{user} {verb} tasks/[a-f0-9-]+ 404$", owners, re.M)
    assert len(re.findall(r"^None GET .* 401$", owners, re.M)) == 4
    assert re.findall(r"git diff .* exit= (\d+)$", owners, re.M) == ["0", "1", "0"]
    assert "gitignore PASS -> FAIL -> PASS" in owners
    matrix = report.split("## Матрица\n")[1].split("\n## ")[0]
    rows = [r for r in matrix.splitlines() if re.match(r"^\|[FSO]\d", r)]
    ids = re.findall(r"^\|([FSO]\d+) ", Path("REQUIREMENTS.md").read_text(), re.M)
    assert len(set(ids)) == 15 and [row[1:3] for row in rows] == ids
    assert all(row.count("|") == 9 and row.count("](") >= 3 for row in rows)
    print("PASS 15 matrix rows")
