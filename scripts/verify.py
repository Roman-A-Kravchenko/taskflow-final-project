"""Cross-check retained acceptance results without starting containers."""
from pathlib import Path
import math
import json
import re
import subprocess as sp


def percentile(rows, p):
    return sorted(x[1] for x in rows)[math.ceil(len(rows)*p/100)-1]


def verify_load(data):
    raw = {}
    seen = []
    for line in data.splitlines():
        if line.startswith('{"clients"'):
            item = json.loads(line)
            raw[item["clients"]] = item["raw"]
        if line.startswith("SUMMARY "):
            result = json.loads(line[8:])
            n = result["clients"]
            seen.append(n)
            rows = raw[n]
            assert len(rows) >= 200 and all(r[2] == "ok" for r in rows)
            assert result["rps"] == len(rows)/result["seconds"] >= 5
            for key, limit in (("all", 700), ("search", 500)):
                sample = rows if key == "all" else [x for x in rows if x[0] == key]
                assert len(sample) == result[key]["n"]
                for p in (50, 95, 99):
                    assert result[key][f"p{p}"] == percentile(sample, p)
                assert result[key]["p95"] <= limit and result[key]["errors"] == 0
            print("verified", n, len(rows), result["all"]["p95"], result["search"]["p95"])
    assert seen == [1, 2, 4]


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


if __name__ == "__main__":
    verify_links()
    root = Path("evidence/final")
    index = (root / "index.txt").read_text()
    assert index.count("exit=0") == 8 and not re.search(r"exit=[1-9]", index)
    sha = index.splitlines()[0]
    sp.run(["git", "diff", "--exit-code", sha, "HEAD", "--", "app", "static", "worker.py",
            "migrations", "requirements.txt", "Dockerfile", "docker-compose.yml", "tests"], check=True)
    verify_load(Path("evidence/first/load.txt").read_text())
    verify_load((root / "load.txt").read_text())
    control = Path("evidence/control.txt").read_text()
    starts = re.findall(r"^ready_s ([0-9.]+)", control, re.M)
    assert len(starts) == 2 and max(map(float, starts)) <= 180
    assert "PASS history" in control and "Ran 27 tests" in control and control.endswith("exit=0\n")
    audit = (root / "audit.txt").read_text()
    assert "hits []" in audit and audit.count('"active": []') == 15
    assert Path("evidence/aux.txt").read_text().count("PASS -> FAIL -> PASS") == 2
    mutations = (root / "mutations.txt").read_text()
    assert mutations.count("PASS -> FAIL -> PASS") == mutations.count("FAILED (failures=1)") == 22
    drill = (root / "drill.txt").read_text()
    assert "lost=0 duplicates=0" in drill and "differences=0" in drill
    pairs = re.findall(r" (\d+\|[a-f0-9]{32})$", drill, re.M)
    assert len(pairs) == 6 and pairs[:3] == pairs[3:]
    reported = Path("REPORT.md").read_text()
    for line in (root / "load.txt").read_text().splitlines():
        if line.startswith("SUMMARY "):
            result = json.loads(line[8:])
            for group in ("all", "search"):
                for key in ("p50", "p95", "p99"):
                    assert str(result[group][key]).replace(".", ",") in reported
    matrix = Path("REPORT.md").read_text().split("## Матрица\n")[1].split("\n## ")[0]
    rows = [r for r in matrix.splitlines() if re.match(r"^\|[FSO]\d", r)]
    assert len(rows) == 15 and all(row.count("|") == 9 and row.count("](") >= 3 for row in rows)
    print("PASS 22 mutations, 3 table checksums, 15 matrix rows")
