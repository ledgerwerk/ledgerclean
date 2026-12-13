from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from ledgerclean.cli import app

runner = CliRunner()


def test_status_json(store: Path) -> None:
    result = runner.invoke(app, ["status", str(store), "--json"])
    assert result.exit_code == 0, result.stdout
    assert '"kind": "ledgerclean-status"' in result.stdout
    assert '"canonical"' in result.stdout


def test_projects_json(store: Path) -> None:
    result = runner.invoke(app, ["projects", str(store), "--json"])
    assert result.exit_code == 0, result.stdout
    assert '"tool": "taskledger"' in result.stdout
