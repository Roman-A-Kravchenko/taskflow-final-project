"""Exercise the fixture against an isolated copy without text rendering."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import shutil
import subprocess as sp

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    for name in ("app", "static", "tests", "scripts"):
        shutil.copytree(name, root / name)
    script = root / "static/app.js"
    original = script.read_text()
    modified = original.replace('querySelector("h3").textContent = task.title',
                                'querySelector("h3").innerHTML = task.title')
    assert original != modified
    for stage, source in [("before", original), ("removed", modified), ("restored", original)]:
        script.write_text(source)
        print(datetime.now(timezone.utc).isoformat(), stage, "python3 scripts/ui.py")
        result = sp.run(["python3", "scripts/ui.py"], cwd=root, capture_output=True, text=True, timeout=80)
        print(result.stdout, result.stderr, "exit=", result.returncode)
        if stage == "removed":
            assert result.returncode == 1 and "error create / escaping / date" in result.stdout
        else:
            assert result.returncode == 0
    print("PASS -> FAIL -> PASS")
