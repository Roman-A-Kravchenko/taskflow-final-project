"""Cross-check F2/F3 on an empty, disposable Compose volume over HTTP."""
from base64 import b64encode
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request

from client import base, env, urlopen


def request(user, path, status=200, method="GET", body=None, version=1):
    headers = {"Content-Type": "application/json", "If-Match": f'"{version}"'}
    if user:
        credentials = f"{user}:{env[user.upper() + '_PASSWORD']}"
        headers["Authorization"] = "Basic " + b64encode(credentials.encode()).decode()
    req = Request(base + "/api/" + path, method=method, headers=headers,
                  data=json.dumps(body).encode() if body else None)
    try:
        response = urlopen(req, timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        print(user, method, path, response.status)
        assert response.status == status
        return json.load(response) if status != 204 else None


def verify(owner, other, mine, foreign):
    assert request(owner, "statistics") == dict(total=1, new=1, done=0, in_progress=0)
    assert request(owner, "tasks")["items"] == [mine]
    assert request(owner, "tasks?q=" + other)["items"] == []
    path = "tasks/" + foreign["id"]
    for method in ("GET", "PATCH", "DELETE"):
        request(owner, path, 404, method, {"title": "replaced"} if method == "PATCH" else None)
    assert request(other, path) == foreign
    for route in ("history", path + "/history"):
        request(None, route, 401)
    empty(owner, path)


def empty(owner, path):
    result = request(owner, path + "/history")
    assert result["total"] == result["pending"] == 0 and result["items"] == []


if __name__ == "__main__":
    if not __debug__ or not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("tfowners"):
        raise SystemExit("Use a fresh tfowners project without Python optimization")
    users = ("alice", "bob")
    for user in users:
        assert request(user, "history")["total"] == 0
    cards = {u: request(u, "tasks", 201, "POST", {"title": u}) for u in users}
    request("bob", "worker", 403)
    for u, v in (users, users[::-1]):
        verify(u, v, cards[u], cards[v])
    for u in users:
        request(u, "tasks/" + cards[u]["id"], 204, "DELETE")
    for _ in range(30):
        if request("alice", "worker")["pending"] == 0:
            break
        time.sleep(.5)
    for u, v in (users, users[::-1]):
        empty(u, "tasks/" + cards[v]["id"])
        for route in ("history", "tasks/" + cards[u]["id"] + "/history"):
            result = request(u, route)
            assert result["total"] == 2 and result["pending"] == 0
            assert [e["action"] for e in result["items"]] == ["deleted", "created"]
            assert {e["task_id"] for e in result["items"]} == {cards[u]["id"]}
            assert result["items"][0]["payload"]["before"] == cards[u]
            assert result["items"][1]["payload"]["after"] == cards[u]
    print("PASS two owners, zero foreign items, writes or events")
