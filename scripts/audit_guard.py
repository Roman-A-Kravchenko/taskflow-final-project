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
