"""Run inside the API image. Each subprocess imports its own temporary copy."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

# Target, removed rule, replacement, required assertion failure
cases = {
    "auth": ("api", "and auth.password and hmac.compare_digest(", "and auth.password and (True or hmac.compare_digest(", "200 != 401"),
    "operator": ("api", 'and g.owner != "alice"', "and False", "200 != 403"),
    "detail": ("api", " or task.owner != g.owner", "", "200 != 404"),
    "list": ("api", "select(Task).where(Task.owner == g.owner)", "select(Task)", "1 != 0"),
    "stats": ("api", ".where(Task.owner == g.owner).group_by", ".group_by", "1 != 0"),
    "journal": ("history", ".where(Event.owner == g.owner)", "", "1 != 0"),
    "input": ("domain", "1 <= len(title.strip())", "0 <= len(title.strip())", "201 != 422"),
    "extra": ("domain", "if extra:", "if False:", "Invalid not raised"),
    "status": ("domain", 'if "status" in values', 'if False and "status" in values', "Invalid not raised"),
    "date": ("domain", 'raise Invalid("Такой даты нет в календаре") from None', 'pass', "Invalid not raised"),
    "description": ("domain", "len(desc) > 5000", "len(desc) > 5001", "Invalid not raised"),
    "title": ("domain", "len(title.strip()) <= 200", "len(title.strip()) <= 201", "Invalid not raised"),
    "page": ("domain", "1 <= page", "0 <= page", "Invalid not raised"),
    "version": ("api", 'if request.headers.get("If-Match") !=', 'if False and request.headers.get("If-Match") !=', "200 != 412"),
    "required": ("api", 'if "If-Match" not in request.headers:', 'if "If-Match" not in request.headers and False:', "412 != 428"),
    "atomic": ("api", "result = task.json()", "result = task.json()\n            db.commit()", "1 != 0"),
    "replay": ("worker", "db.merge(History", "db.add(History", "2 != 1"),
    "ready": ("api", "db.execute(select(Event.id).limit(1))", "pass", "200 != 503"),
    "age": ("history", 'state["oldest_s"] <= 30', 'True', "200 != 503"),
    "pending": ("history", 'pending=len(rows)-len(items)', 'pending=0', "0 != 1"),
    "retry": ("worker", "        for row in rows:", """        for row in rows:
            row.sent_at = utcnow()
        db.commit()
        for row in rows:""", "0 != 1"),
    "alarm": ("history", 'state["lag_s"] <= 5', 'True', "200 != 503"),
}


def run(name, case):
    module, old, new, marker = case
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for folder in ("app", "tests"):
            shutil.copytree(folder, root / folder)
        shutil.copy("worker.py", root)
        path = root / ("worker.py" if module == "worker" else f"app/{module}.py")
        original = path.read_text()
        assert original.count(old) == 1
        modified = original.replace(old, new)
        if name == "auth":
            modified = modified.replace("passwords[auth.username].encode())):", "passwords[auth.username].encode()))):")
        if name == "atomic":
            modified = modified.replace("with sessions.begin() as db:\n            db.add(task)",
                                        "with sessions() as db:\n            db.add(task)")
            modified = modified.replace("        return result, 201", "            db.commit()\n        return result, 201")
        if name == "retry":
            modified = modified.replace("with sessions.begin() as db:", "with sessions() as db:")
            modified = modified.replace("    return len(rows)", "        db.commit()\n    return len(rows)")
        if name == "replay":
            # Remove the second line of defence only in the private schema.
            modified = modified.replace("        for row in rows:", """        db.execute(text("ALTER TABLE history DROP CONSTRAINT IF EXISTS history_pkey"))
        for row in rows:""")
        for stage, source in [("before", original), ("removed", modified), ("restored", original)]:
            path.write_text(source)
            test = "tests.test_guards.Guards.test_" + name
            if marker == "Invalid not raised":
                test = "tests.test_domain.TaskValidation.test_" + ("bad_pages" if name == "page" else "invalid")
            cmd = [sys.executable, "-B", "-m", "unittest", "-v", test]
            print(datetime.now(timezone.utc).isoformat(), stage, *cmd)
            res = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=30,
                                 env=dict(os.environ, PYTHONPATH=str(root)))
            print(res.stdout, res.stderr, "exit=", res.returncode)
            if stage == "removed":
                assert res.returncode == 1 and "AssertionError: " + marker in res.stderr
                assert "FAILED (failures=1)" in res.stderr
            else:
                assert res.returncode == 0 and "OK" in res.stderr
        print(name, "PASS -> FAIL -> PASS")


if __name__ == "__main__":
    for key in sys.argv[1:] or cases:
        run(key, cases[key])
