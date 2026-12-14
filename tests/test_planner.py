from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from ledgerclean.planner import apply_plan, build_plan


def _age(path: Path, days: int) -> None:
    old = time.time() - days * 86400
    for child in sorted(path.rglob("*"), reverse=True):
        if not child.is_symlink():
            os.utime(child, (old, old))
    os.utime(path, (old, old))


def test_plan_only_aged_backup_children_by_default(store: Path) -> None:
    backups = store / "taskledger-backups"
    old = backups / "old-backup"
    new = backups / "new-backup"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "state.json").write_text("old", encoding="utf-8")
    (new / "state.json").write_text("new", encoding="utf-8")
    _age(old, 120)

    plan = build_plan(store, older_than_days=90)
    plan = build_plan(store, older_than_days=90)
    assert plan["kind"] == "ledgerclean-plan"
    assert plan["candidate_count"] == 1
    assert plan["candidates"][0]["relative_path"] == "taskledger-backups/old-backup"
    assert "taskledger" not in {item["relative_path"] for item in plan["candidates"]}


def test_legacy_is_quarantine_only(store: Path) -> None:
    (store / "task").mkdir()
    plan = build_plan(store, include_backups=False, include_legacy=True)
    assert plan["candidate_count"] == 1
    assert plan["candidates"][0]["allowed_actions"] == ["quarantine"]


def test_apply_quarantine_moves_candidate(store: Path, tmp_path: Path) -> None:
    old = store / "taskledger-backups" / "old"
    old.mkdir(parents=True)
    (old / "x").write_text("x", encoding="utf-8")
    _age(old, 120)
    plan = build_plan(store, older_than_days=90)

    quarantine = tmp_path / "quarantine"
    result = apply_plan(plan, quarantine_root=quarantine)

    assert result["kind"] == "ledgerclean-apply-result"
    assert result["candidate_count"] == 1
    assert not old.exists()
    moved = list(quarantine.rglob("x"))
    assert len(moved) == 1


def test_delete_requires_yes(store: Path) -> None:
    old = store / "taskledger-backups" / "old"
    old.mkdir(parents=True)
    (old / "x").write_text("x", encoding="utf-8")
    _age(old, 120)
    plan = build_plan(store, older_than_days=90)

    with pytest.raises(ValueError, match="requires --yes"):
        apply_plan(plan, action="delete")
    assert old.exists()


def test_apply_rejects_candidate_changed_since_plan(
    store: Path, tmp_path: Path
) -> None:
    old = store / "taskledger-backups" / "old"
    old.mkdir(parents=True)
    file = old / "x"
    file.write_text("x", encoding="utf-8")
    _age(old, 120)
    plan = build_plan(store, older_than_days=90)
    file.write_text("changed", encoding="utf-8")

    with pytest.raises(ValueError, match="changed since planning"):
        apply_plan(plan, quarantine_root=tmp_path / "quarantine")


def test_apply_rejects_candidate_replaced_by_symlink(
    store: Path, tmp_path: Path
) -> None:
    old = store / "taskledger-backups" / "old"
    old.mkdir(parents=True)
    (old / "x").write_text("x", encoding="utf-8")
    _age(old, 120)
    plan = build_plan(store, older_than_days=90)

    replacement = store / "replacement"
    replacement.mkdir()
    old.rename(store / "old-real")
    old.symlink_to(replacement, target_is_directory=True)

    with pytest.raises(ValueError, match="became a symlink"):
        apply_plan(plan, quarantine_root=tmp_path / "quarantine")


def test_apply_rejects_path_traversal_before_mutation(
    store: Path, tmp_path: Path
) -> None:
    outside = store.parent / "outside"
    outside.mkdir()
    victim = outside / "victim"
    victim.write_text("keep", encoding="utf-8")
    plan = build_plan(store)
    plan["candidates"] = [
        {
            "relative_path": "../outside/victim",
            "allowed_actions": ["quarantine"],
            "fingerprint": "not-checked",
        }
    ]
    quarantine = tmp_path / "quarantine"

    with pytest.raises(ValueError, match="escapes store root"):
        apply_plan(plan, quarantine_root=quarantine)

    assert victim.read_text(encoding="utf-8") == "keep"
    assert not quarantine.exists()


def test_apply_rejects_symlink_parent_escape_before_mutation(
    store: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "victim"
    victim.write_text("keep", encoding="utf-8")
    (store / "linked").symlink_to(outside, target_is_directory=True)
    plan = build_plan(store)
    plan["candidates"] = [
        {
            "relative_path": "linked/victim",
            "allowed_actions": ["quarantine"],
            "fingerprint": "not-checked",
        }
    ]
    quarantine = tmp_path / "quarantine"

    with pytest.raises(ValueError, match="escapes store root"):
        apply_plan(plan, quarantine_root=quarantine)

    assert victim.read_text(encoding="utf-8") == "keep"
    assert not quarantine.exists()
