"""Check tracked files and query pinned package versions on PyPI."""
import concurrent.futures
import json
import re
import subprocess as sp
import sys
import time
import urllib.request
from pathlib import Path


def scan():
    paths = sp.check_output(["git", "ls-files", "-z"]).decode().split("\0")[:-1]
    values = [line.split(b"=", 1)[1] for line in Path(".env").read_bytes().splitlines()
              if b"=" in line and len(line.split(b"=", 1)[1]) >= 16]
    assert len(values) >= 3
    rule = re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{36}|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
    hits = []
    for path in paths:
        data = Path(path).read_bytes()
        if path == ".env" or any(v in data for v in values) or rule.search(data):
            hits.append(path)
    print("tracked", len(paths), "generated values", len(values), "hits", hits)
    assert not hits
    sp.run(["git", "check-ignore", ".env"], check=True)


def check(p):
    for attempt in range(3):
        try:
            url = f'https://pypi.org/pypi/{p["name"]}/{p["version"]}/json'
            with urllib.request.urlopen(url, timeout=12) as res:
                issues = json.load(res)["vulnerabilities"]
            return {**p, "url": url, "active": [i["id"] for i in issues if not i["withdrawn"]]}
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1)


if __name__ == "__main__":
    scan()
    if "--files" not in sys.argv:
        packages = json.loads(sp.check_output(["docker", "compose", "exec", "-T", "api",
                                            "python", "-m", "pip", "list", "--format=json",
                                            "--disable-pip-version-check"]))
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(check, packages))
        print(json.dumps(rows, indent=2))
        assert rows and not any(p["active"] for p in rows)
