from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from platformdirs import user_state_path

from ledgerclean.fs import fingerprint_path, is_inside, scan_usage
from ledgerclean.models import CleanupCandidate
from ledgerclean.store import inventory_store, validate_store

PLAN_SCHEMA_VERSION = 1
ApplyAction = Literal["quarantine", "delete"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds")


def _candidate_id(relative_path: str, fingerprint: str) -> str:
    digest = hashlib.sha256(f"{relative_path}\0{fingerprint}".encode()).hexdigest()
    return digest[:12]


def _is_old_enough(path: Path, *, cutoff_ns: int) -> bool:
    usage = scan_usage(path)
    newest = usage.latest_mtime_ns
    return newest > 0 and newest <= cutoff_ns


def _candidate(
    path: Path,
    *,
    root: Path,
    category: Literal["backup", "legacy"],
    allowed_actions: tuple[ApplyAction, ...],
    reason: str,
) -> CleanupCandidate:
    usage = scan_usage(path)
    fingerprint = fingerprint_path(path)
    relative = path.relative_to(root).as_posix()
    return CleanupCandidate(
        candidate_id=_candidate_id(relative, fingerprint),
        path=path,
        relative_path=relative,
        category=category,
        allowed_actions=allowed_actions,
        reason=reason,
        usage=usage,
        fingerprint=fingerprint,
        newest_mtime_ns=usage.latest_mtime_ns,
    )


def build_plan(
    root: Path,
    *,
    older_than_days: int = 90,
    include_backups: bool = True,
    include_legacy: bool = False,
) -> dict[str, Any]:
    if older_than_days < 0:
        raise ValueError("older_than_days must be non-negative")
    root = validate_store(root)
    now = utc_now()
    cutoff_ns = int((now.timestamp() - older_than_days * 86400) * 1_000_000_000)
    candidates: list[CleanupCandidate] = []

    for entry in inventory_store(root):
        if include_backups and entry.kind == "backup" and entry.path.is_dir():
            for child in sorted(entry.path.iterdir(), key=lambda p: p.name):
                if child.is_symlink() or not (child.is_file() or child.is_dir()):
                    continue
                if not _is_old_enough(child, cutoff_ns=cutoff_ns):
                    continue
                candidates.append(
                    _candidate(
                        child,
                        root=root,
                        category="backup",
                        allowed_actions=("quarantine", "delete"),
                        reason=f"backup item older than {older_than_days} days",
                    )
                )
        if include_legacy and entry.kind == "legacy" and entry.path.is_dir():
            candidates.append(
                _candidate(
                    entry.path,
                    root=root,
                    category="legacy",
                    allowed_actions=("quarantine",),
                    reason="legacy-looking top-level directory; "
                    "MVP allows quarantine only",
                )
            )

    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "kind": "ledgerclean-plan",
        "created_at": now.isoformat(timespec="seconds"),
        "store_root": str(root),
        "older_than_days": older_than_days,
        "policy": {
            "include_backups": include_backups,
            "include_legacy": include_legacy,
            "canonical_data_deletion": False,
        },
        "candidate_count": len(candidates),
        "apparent_bytes": sum(c.usage.apparent_bytes for c in candidates),
        "physical_bytes": sum(c.usage.physical_bytes for c in candidates),
        "candidates": [candidate.to_dict() for candidate in candidates],
    }


def write_plan(plan: dict[str, Any], path: Path) -> Path:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.expanduser().read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("cleanup plan must contain a JSON object")  # noqa: TRY004
    if data.get("schema_version") != PLAN_SCHEMA_VERSION:
        raise ValueError("unsupported cleanup plan schema")
    if data.get("kind") != "ledgerclean-plan":
        raise ValueError("not a ledgerclean plan")
    return data


def _default_quarantine_root() -> Path:
    return user_state_path("ledgerclean") / "quarantine"


def _history_dir() -> Path:
    return user_state_path("ledgerclean") / "history"


def _record_history(result: dict[str, Any]) -> Path:
    directory = _history_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:8]
    path = directory / f"{stamp}-{digest}.json"
    path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def apply_plan(
    plan: dict[str, Any],
    *,
    action: ApplyAction = "quarantine",
    yes: bool = False,
    quarantine_root: Path | None = None,
) -> dict[str, Any]:
    root = validate_store(Path(str(plan["store_root"])))
    if action == "delete" and not yes:
        raise ValueError("destructive delete requires --yes")

    candidates = plan.get("candidates")
    if not isinstance(candidates, list):
        raise ValueError("plan candidates must be a list")  # noqa: TRY004

    run_stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
    qroot = (quarantine_root or _default_quarantine_root()).expanduser().resolve()
    applied: list[dict[str, Any]] = []

    # Validate everything before the first mutation.
    validated: list[tuple[dict[str, Any], Path]] = []
    for raw in candidates:
        if not isinstance(raw, dict):
            raise ValueError("invalid candidate entry")  # noqa: TRY004
        relative = str(raw.get("relative_path") or "")
        if not relative:
            raise ValueError("candidate has no relative_path")
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError(f"candidate escapes store root: {relative}")
        candidate_path = root / relative_path
        if candidate_path.is_symlink():
            raise ValueError(f"candidate became a symlink: {relative}")
        if not is_inside(candidate_path, root):
            raise ValueError(f"candidate escapes store root: {relative}")
        if candidate_path.resolve(strict=False) == root:
            raise ValueError("store root itself can never be a candidate")
        if not candidate_path.exists():
            raise ValueError(f"candidate disappeared since planning: {relative}")
        allowed = raw.get("allowed_actions")
        if not isinstance(allowed, list) or action not in allowed:
            raise ValueError(f"action {action!r} is not allowed for {relative}")
        actual_fingerprint = fingerprint_path(candidate_path)
        if actual_fingerprint != raw.get("fingerprint"):
            raise ValueError(f"candidate changed since planning: {relative}")
        validated.append((raw, candidate_path))

    for raw, candidate_path in validated:
        relative = str(raw["relative_path"])
        usage = scan_usage(candidate_path)
        if action == "quarantine":
            destination = qroot / run_stamp / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise ValueError(
                    f"quarantine destination already exists: {destination}"
                )
            shutil.move(str(candidate_path), str(destination))
            destination_text: str | None = str(destination)
        else:
            if candidate_path.is_dir():
                shutil.rmtree(candidate_path)
            else:
                candidate_path.unlink()
            destination_text = None
        applied.append(
            {
                "candidate_id": raw.get("candidate_id"),
                "relative_path": relative,
                "action": action,
                "destination": destination_text,
                "apparent_bytes": usage.apparent_bytes,
                "physical_bytes": usage.physical_bytes,
            }
        )

    result: dict[str, Any] = {
        "schema_version": 1,
        "kind": "ledgerclean-apply-result",
        "applied_at": iso_now(),
        "store_root": str(root),
        "action": action,
        "candidate_count": len(applied),
        "apparent_bytes": sum(int(item["apparent_bytes"]) for item in applied),
        "physical_bytes": sum(int(item["physical_bytes"]) for item in applied),
        "applied": applied,
    }
    history_path = _record_history(result)
    result["history_path"] = str(history_path)
    return result
