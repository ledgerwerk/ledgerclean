from __future__ import annotations

import json
from pathlib import Path

from ledgercore import StorageBinding, write_storage_binding
from typer.testing import CliRunner

from ledgerclean import __version__
from ledgerclean.cli import app

runner = CliRunner()


PROJECT_UUID = "081c7c05-2d10-42b7-9b37-3d814c2f400a"


def _write_external_binding(path: Path, *, tool: str, mount: str = "data") -> None:
    path.mkdir(parents=True, exist_ok=True)
    write_storage_binding(
        path,
        StorageBinding(
            schema_version=1,
            layout_version=3,
            project_uuid=PROJECT_UUID,
            project_name="example",
            tool=tool,
            mount=mount,
            storage="external",
        ),
    )


def test_status_json(store: Path) -> None:
    result = runner.invoke(app, ["status", str(store), "--json"])
    assert result.exit_code == 0, result.stdout
    assert '"kind": "ledgerclean-status"' in result.stdout
    assert '"canonical"' in result.stdout


def test_projects_json(store: Path) -> None:
    result = runner.invoke(app, ["projects", str(store), "--json"])
    assert result.exit_code == 0, result.stdout
    assert '"tool": "taskledger"' in result.stdout

    payload = json.loads(result.stdout)
    assert payload["kind"] == "ledgerclean-projects"
    assert len(payload["mounts"]) == 1
    assert payload["mounts"][0]["storage"] == "external"


def test_projects_json_excludes_inactive_backup_markers(store: Path) -> None:
    snapshot_mount = (
        store
        / "taskledger-backups"
        / "snapshot"
        / "copy"
        / "taskledger"
        / PROJECT_UUID
        / "data"
    )
    _write_external_binding(snapshot_mount, tool="taskledger")

    result = runner.invoke(app, ["projects", str(store), "--json"])

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["kind"] == "ledgerclean-projects"
    assert [mount["path"] for mount in payload["mounts"]] == [
        str(store / "taskledger" / PROJECT_UUID / "data")
    ]


def test_status_json_does_not_promote_noncanonical_markers(store: Path) -> None:
    _write_external_binding(
        store / "fake-tool" / "legacy" / "copied",
        tool="fake-tool",
    )

    result = runner.invoke(app, ["status", str(store), "--json"])

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    fake_tool = next(
        entry for entry in payload["entries"] if entry["relative_path"] == "fake-tool"
    )
    assert fake_tool["kind"] == "unknown"
    assert fake_tool["binding_count"] == 0


def test_version_option_displays_dynamic_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.stdout
    assert result.stdout.strip() == __version__
