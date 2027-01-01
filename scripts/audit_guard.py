"""Check scanner behaviour using an isolated Git repository and synthetic fixtures."""
import os
from pathlib import Path
import subprocess as sp
import tempfile
from datetime import datetime, timezone

audit = Path("scripts/audit.py").resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    sp.run(["git", "init", "-q", tmp], check=True)
    (root / ".gitignore").write_text(".env\n")
    (root / ".env").write_text("".join(f"P{i}={os.urandom(18).hex()}\n" for i in range(3)))
    for stage in ("before", "removed", "restored"):
        sample = (root / ".env").read_text() if stage == "removed" else "example only"
        (root / "sample").write_text(sample)
        sp.run(["git", "add", "sample", ".gitignore"], cwd=root, check=True)
        result = sp.run(["python3", audit, "--files"], cwd=root, capture_output=True, text=True)
        print(datetime.now(timezone.utc).isoformat(), stage, "python3 audit.py --files")
        print(result.stdout, result.stderr, "exit=", result.returncode)
        if stage == "removed":
            assert result.returncode == 1 and "hits ['sample']" in result.stdout
        else:
            assert result.returncode == 0
    print("PASS -> FAIL -> PASS")

# Distinguish the scanner's positive control above from removal of the actual
# Git exclusion. Use a fresh index for each run, even after the failed check.
rules = Path(".gitignore").read_text()
assert rules.splitlines().count(".env") == 1
with tempfile.TemporaryDirectory() as folder:
    repo = Path(folder)
    sp.run(["git", "init", "-q", folder], check=True)
    (repo / ".env").write_text("P=synthetic-fixture\n")
    for stage in ("before", "removed", "restored"):
        (repo / ".gitignore").write_text(
            rules.replace("\n.env\n", "\n") if stage == "removed" else rules)
        env = dict(os.environ, LC_ALL="C", GIT_INDEX_FILE=str(repo / ".git" / stage))
        cmd = ["git", "-c", "core.excludesFile=/dev/null", "add", "--all"]
        sp.run(cmd, cwd=repo, env=env, check=True)
        result = sp.run(["git", "diff", "--cached", "--exit-code", "--name-only", "--", ".env"],
                        cwd=repo, env=env, capture_output=True, text=True)
        code = result.returncode
        assert result.stdout.strip() == (".env" if code else "") and not result.stderr
        print(datetime.now(timezone.utc).isoformat(), stage, "git add --all",
              "git diff --cached --exit-code --name-only -- .env",
              "stdout=", repr(result.stdout), "exit=", code)
        assert code == int(stage == "removed")
    print("gitignore PASS -> FAIL -> PASS")
