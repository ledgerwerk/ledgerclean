from __future__ import annotations

from pathlib import Path

from ledgerclean.store import discover_mounts, doctor, inventory_store


def test_inventory_classifies_bound_tool_as_canonical(store: Path) -> None:
    entries = {entry.relative_path: entry for entry in inventory_store(store)}
    assert entries["taskledger"].kind == "canonical"
    assert entries["taskledger"].binding_count == 1


def test_projects_reads_ledgercore_binding(store: Path) -> None:
    mounts = discover_mounts(store)
    assert len(mounts) == 1
    mount = mounts[0]
    assert mount.tool == "taskledger"
    assert mount.mount == "data"
    assert mount.storage == "external"
    assert mount.canonical_path is True


def test_doctor_reports_legacy_and_unknown(store: Path) -> None:
    (store / "task").mkdir()
    (store / "mystery").mkdir()
    codes = {finding.code for finding in doctor(store)}
    assert "legacy-top-level" in codes
    assert "unknown-top-level" in codes
