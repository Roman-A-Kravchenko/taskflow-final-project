"""From a fresh clone only, after building the images."""
import os
import subprocess as sp
import time
import sys


def run(*cmd):
    print(time.strftime("%FT%T%z"), *cmd, flush=True)
    sp.run(cmd, check=True, timeout=200)


def start(*args):
    t = time.monotonic()
    run("docker", "compose", *args)
    from client import call
    print(call("worker"))
    elapsed = time.monotonic()-t
    print("ready_s", elapsed)
    assert elapsed <= 180


if __name__ == "__main__":
    assert os.environ["COMPOSE_PROJECT_NAME"].startswith("tfclean")
    run("git", "rev-parse", "HEAD")
    run("git", "status", "--short")
    run("python3", "scripts/init_env.py")
    start("up", "-d", "--build", "--wait")
    from client import call
    if "--browser" in sys.argv:
        run("python3", "scripts/live_ui.py")
    item = call("tasks", "POST", {"title": "control"}, expected=201)
    run("docker", "compose", "stop")
    start("up", "-d", "--wait")
    result = call("tasks/" + item["id"])
    print(result)
    assert result == item
    run("python3", "scripts/check_history.py")
    run("docker", "compose", "exec", "-T", "api", "python", "-m", "unittest", "discover", "-s", "tests", "-v")
