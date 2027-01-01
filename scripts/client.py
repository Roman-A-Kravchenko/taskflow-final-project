"""Small loopback client for the lab. Credentials never enter the command line."""
import base64
import json
import os
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

env = dict(line.split("=", 1) for line in Path(".env").read_text().splitlines() if "=" in line)
urlopen = build_opener(ProxyHandler({})).open
base = "http://127.0.0.1:" + os.getenv("TASKFLOW_PORT", "8080")
token = base64.b64encode(("alice:" + env["ALICE_PASSWORD"]).encode()).decode()


def call(path, method="GET", body=None, version=None, expected=200):
    headers = {"Content-Type": "application/json", "Authorization": "Basic " + token}
    if version:
        headers["If-Match"] = f'"{version}"'
    req = Request(base + "/api/" + path, method=method, headers=headers,
                  data=json.dumps(body).encode() if body else None)
    try:
        res = urlopen(req, timeout=6)
    except HTTPError as exc:
        res = exc
    with res:
        data = json.load(res) if res.status != 204 else None
        if res.status != expected:
            raise AssertionError((path, res.status, data))
        return data


if __name__ == "__main__":
    import sys
    try:
        print(call(sys.argv[1] if len(sys.argv) > 1 else "worker"))
    except AssertionError as error:
        sys.exit(str(error))
