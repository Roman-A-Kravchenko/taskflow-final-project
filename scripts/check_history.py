import time
from client import call

task = call("tasks", "POST", {"title": "Сдать отчёт", "description": "Практика"}, expected=201)
path = "tasks/" + task["id"]
assert call(path) == task
updated = call(path, "PATCH", {"status": "done"}, task["version"])
assert updated["description"] == task["description"]
call(path, "DELETE", version=updated["version"], expected=204)
call(path, expected=404)
for _ in range(30):
    history = call(path + "/history")
    if history["pending"] == 0:
        break
    time.sleep(1)
print(history)
deleted, change, created = history["items"]
assert [e["action"] for e in history["items"]] == ["deleted", "updated", "created"]
assert created["payload"]["after"] == change["payload"]["before"] == task
assert deleted["payload"]["before"] == change["payload"]["after"] == updated
assert change["changes"] == {"status": ["new", "done"]}
print("PASS", task["id"], "created, updated, deleted")
