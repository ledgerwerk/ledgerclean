from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any


def git_storage_status(root: Path) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not (root / ".git").exists():
        return {
            "kind": "git-storage-status",
            "root": str(root),
            "available": False,
            "reason": "no .git directory found",
        }
    proc = subprocess.run(
        ["git", "count-objects", "-vH"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "kind": "git-storage-status",
            "root": str(root),
            "available": False,
            "reason": proc.stderr.strip() or f"git exited {proc.returncode}",
        }
    values: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        values[key.strip()] = value.strip()
    return {
        "kind": "git-storage-status",
        "root": str(root),
        "available": True,
        "values": values,
    }
