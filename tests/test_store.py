from __future__ import annotations

from pathlib import Path

from ledgercore import StorageBinding, write_storage_binding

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


PROJECT_UUID = "081c7c05-2d10-42b7-9b37-3d814c2f400a"
OTHER_UUID = "39fca8dc-34ce-4e51-9aef-4224d2ec7ba8"


def _write_binding(
    path: Path,
    *,
    tool: str = "taskledger",
    project_uuid: str = PROJECT_UUID,
    mount: str = "data",
    storage: str = "external",
) -> None:
    path.mkdir(parents=True, exist_ok=True)
    write_storage_binding(
        path,
        StorageBinding(
            schema_version=1,
            layout_version=3,
            project_uuid=project_uuid,
            project_name="example",
            tool=tool,
            mount=mount,
            storage=storage,
        ),
    )


def test_backup_snapshot_markers_are_inactive(store: Path) -> None:
    snapshot = store / "taskledger-backups" / "snapshot"
    _write_binding(snapshot / "project" / ".ledger" / "taskledger", storage="project")
    _write_binding(snapshot / "copy" / "taskledger" / PROJECT_UUID / "data")

    assert [mount.path for mount in discover_mounts(store)] == [
        store / "taskledger" / PROJECT_UUID / "data"
    ]
    assert not {
        finding.code for finding in doctor(store) if finding.code.startswith("binding-")
    }
    entries = {entry.relative_path: entry for entry in inventory_store(store)}
    assert entries["taskledger-backups"].kind == "backup"


def test_legacy_tree_marker_is_inactive(store: Path) -> None:
    marker = store / "plan" / "planledger" / PROJECT_UUID / ".ledger-project.toml"
    marker.parent.mkdir(parents=True)
    marker.write_text("layout_version = 'old'\n", encoding="utf-8")

    findings = doctor(store)

    assert not any(finding.code == "binding-invalid" for finding in findings)
    legacy_paths = [
        finding.path for finding in findings if finding.code == "legacy-top-level"
    ]
    assert legacy_paths == [store / "plan"]


def test_project_root_marker_is_inactive(store: Path) -> None:
    marker = store / "taskledger" / PROJECT_UUID / ".ledger-project.toml"
    marker.write_text("layout_version = 'old'\n", encoding="utf-8")

    mounts = discover_mounts(store)

    assert [mount.path for mount in mounts] == [
        store / "taskledger" / PROJECT_UUID / "data"
    ]
    assert not any(finding.code == "binding-invalid" for finding in doctor(store))


def test_non_token_hidden_and_nested_markers_are_inactive(store: Path) -> None:
    project = store / "taskledger" / PROJECT_UUID
    _write_binding(project / "data.layout6-backup-abc")
    _write_binding(project / ".stage-abc")

    _write_binding(
        store / "InvalidTool" / PROJECT_UUID / "data",
        tool="InvalidTool",
    )
    _write_binding(project / "data" / "nested" / "taskledger" / OTHER_UUID / "data")

    mounts = discover_mounts(store)

    assert [mount.path for mount in mounts] == [project / "data"]
    assert not any(finding.code.startswith("binding-") for finding in doctor(store))


def test_malformed_marker_in_canonical_slot_is_reported(store: Path) -> None:
    marker = store / "taskledger" / PROJECT_UUID / "broken" / ".ledger-project.toml"
    marker.parent.mkdir()
    marker.write_text("layout_version = 'old'\n", encoding="utf-8")

    finding = next(
        finding
        for finding in doctor(store)
        if finding.code == "binding-invalid" and finding.path == marker
    )

    assert finding.severity == "error"


def test_non_external_marker_in_canonical_slot_is_reported(store: Path) -> None:
    _write_binding(
        store / "taskledger" / PROJECT_UUID / "cache",
        mount="cache",
        storage="user-data",
    )

    assert any(finding.code == "binding-storage-mismatch" for finding in doctor(store))


def test_identity_mismatch_in_canonical_slot_is_untrusted(store: Path) -> None:
    slot = store / "taskledger" / PROJECT_UUID / "other"
    _write_binding(slot, mount="data")

    mount = next(mount for mount in discover_mounts(store) if mount.path == slot)

    assert mount.canonical_path is False
    assert mount.active_external is False
    assert any(
        finding.code == "binding-noncanonical-path" and finding.path == slot
        for finding in doctor(store)
    )


def test_noncanonical_marker_does_not_promote_top_level_tool(store: Path) -> None:
    _write_binding(store / "fake-tool" / "legacy" / "copied", tool="fake-tool")

    entry = next(
        entry for entry in inventory_store(store) if entry.path.name == "fake-tool"
    )

    assert entry.kind == "unknown"
    assert entry.binding_count == 0


def test_symlink_project_directory_is_not_traversed(
    store: Path, tmp_path: Path
) -> None:
    copied_project = tmp_path / "copied-project"
    _write_binding(copied_project / "data")
    linked_project = store / "taskledger" / OTHER_UUID
    linked_project.symlink_to(copied_project, target_is_directory=True)

    mounts = discover_mounts(store)

    assert [mount.path for mount in mounts] == [
        store / "taskledger" / PROJECT_UUID / "data"
    ]


def test_symlink_marker_in_canonical_slot_is_reported(
    store: Path, tmp_path: Path
) -> None:
    target = tmp_path / "marker-target"
    _write_binding(target)
    slot = store / "taskledger" / OTHER_UUID / "data"
    slot.mkdir(parents=True)
    marker = slot / ".ledger-project.toml"
    marker.symlink_to(target / ".ledger-project.toml")

    mount = next(mount for mount in discover_mounts(store) if mount.path == slot)

    assert mount.error is not None
    assert any(
        finding.code == "binding-invalid" and finding.path == marker
        for finding in doctor(store)
    )
