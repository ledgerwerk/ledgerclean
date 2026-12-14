from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from ledgerclean import __version__
from ledgerclean.formatting import human_bytes
from ledgerclean.fs import iter_regular_files
from ledgerclean.gitinfo import git_storage_status
from ledgerclean.planner import apply_plan, build_plan, load_plan, write_plan
from ledgerclean.store import discover_mounts, inventory_store, validate_store
from ledgerclean.store import doctor as doctor_store

app = typer.Typer(
    name="ledgerclean",
    help="Safe inventory, diagnostics, and cleanup planning for "
    "Ledgerwerk external stores.",
    no_args_is_help=True,
    invoke_without_command=True,
)
git_app = typer.Typer(help="Inspect Git storage separately from working-tree storage.")
app.add_typer(git_app, name="git")
console = Console()

RootArg = Annotated[
    Path,
    typer.Argument(
        exists=True,
        file_okay=False,
        dir_okay=True,
        resolve_path=True,
        help="Ledgerwerk external store root.",
    ),
]


def _json_print(payload: object) -> None:
    typer.echo(json.dumps(payload, indent=2, sort_keys=True))


def _fail(exc: Exception) -> None:
    console.print(f"[red]error:[/red] {exc}")
    raise typer.Exit(2) from exc


@app.callback()
def root_callback(
    version: Annotated[
        bool,
        typer.Option("--version", help="Show version and exit.", is_eager=True),
    ] = False,
) -> None:
    if version:
        typer.echo(__version__)
        raise typer.Exit()


@app.command()
def status(
    root: RootArg = Path("."),
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Show top-level storage usage and conservative classification."""
    try:
        entries = inventory_store(root)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    apparent_bytes = sum(e.usage.apparent_bytes for e in entries)
    physical_bytes = sum(e.usage.physical_bytes for e in entries)
    payload = {
        "schema_version": 1,
        "kind": "ledgerclean-status",
        "store_root": str(validate_store(root)),
        "apparent_bytes": apparent_bytes,
        "physical_bytes": physical_bytes,
        "entries": [e.to_dict() for e in entries],
    }
    if as_json:
        _json_print(payload)
        return
    table = Table(title=f"Ledger store: {payload['store_root']}")
    table.add_column("Path")
    table.add_column("Kind")
    table.add_column("Apparent", justify="right")
    table.add_column("Physical", justify="right")
    table.add_column("Files", justify="right")
    table.add_column("Bindings", justify="right")
    for entry in entries:
        table.add_row(
            entry.relative_path,
            entry.kind,
            human_bytes(entry.usage.apparent_bytes),
            human_bytes(entry.usage.physical_bytes),
            str(entry.usage.files),
            str(entry.binding_count),
        )
    console.print(table)
    console.print(
        f"Total: {human_bytes(apparent_bytes)} apparent, "
        f"{human_bytes(physical_bytes)} physical"
    )


@app.command()
def projects(
    root: RootArg = Path("."),
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """List Ledgercore-owned mount bindings discovered in the store."""
    try:
        mounts = discover_mounts(root)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    payload = {
        "schema_version": 1,
        "kind": "ledgerclean-projects",
        "store_root": str(validate_store(root)),
        "mounts": [m.to_dict() for m in mounts],
    }
    if as_json:
        _json_print(payload)
        return
    table = Table(title="Ledgercore mount bindings")
    table.add_column("Tool")
    table.add_column("Project UUID")
    table.add_column("Mount")
    table.add_column("Storage")
    table.add_column("Apparent", justify="right")
    table.add_column("Canonical")
    table.add_column("Path")
    for mount in mounts:
        table.add_row(
            mount.tool or "-",
            mount.project_uuid or "-",
            mount.mount or "-",
            mount.storage or "-",
            human_bytes(mount.usage.apparent_bytes),
            "yes" if mount.canonical_path else "no",
            mount.relative_path,
        )
    console.print(table)


@app.command()
def largest(
    root: RootArg = Path("."),
    limit: Annotated[
        int, typer.Option("--limit", min=1, help="Number of files to show.")
    ] = 30,
    include_git: Annotated[
        bool, typer.Option("--include-git", help="Include files below .git.")
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Find the largest regular files without following symlinks."""
    try:
        root = validate_store(root)
        files = sorted(
            iter_regular_files(root, include_git=include_git),
            key=lambda item: item.apparent_bytes,
            reverse=True,
        )[:limit]
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    payload = {
        "schema_version": 1,
        "kind": "ledgerclean-largest",
        "store_root": str(root),
        "files": [item.to_dict() for item in files],
    }
    if as_json:
        _json_print(payload)
        return
    table = Table(title=f"Largest {len(files)} files")
    table.add_column("Apparent", justify="right")
    table.add_column("Physical", justify="right")
    table.add_column("Path")
    for item in files:
        table.add_row(
            human_bytes(item.apparent_bytes),
            human_bytes(item.physical_bytes),
            item.relative_path,
        )
    console.print(table)


@app.command()
def doctor(
    root: RootArg = Path("."),
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Check store identity, ownership markers, legacy paths, and unknown paths."""
    try:
        findings = doctor_store(root)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    payload = {
        "schema_version": 1,
        "kind": "ledgerclean-doctor",
        "store_root": str(root.resolve()),
        "findings": [finding.to_dict() for finding in findings],
    }
    if as_json:
        _json_print(payload)
        return
    table = Table(title="Ledgerclean doctor")
    table.add_column("Severity")
    table.add_column("Code")
    table.add_column("Path")
    table.add_column("Message")
    for finding in findings:
        table.add_row(
            finding.severity,
            finding.code,
            "-" if finding.path is None else str(finding.path),
            finding.message,
        )
    console.print(table)
    if any(f.severity == "error" for f in findings):
        raise typer.Exit(1)


@app.command("plan")
def plan_cleanup(
    root: RootArg = Path("."),
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Write the reviewed JSON plan here."),
    ] = Path("ledgerclean-plan.json"),
    older_than: Annotated[
        int,
        typer.Option("--older-than", min=0, help="Minimum candidate age in days."),
    ] = 90,
    include_backups: Annotated[
        bool,
        typer.Option(
            "--include-backups/--no-include-backups",
            help="Plan cleanup of aged direct children in backup containers.",
        ),
    ] = True,
    include_legacy: Annotated[
        bool,
        typer.Option(
            "--include-legacy",
            help="Add legacy-looking top-level directories as "
            "quarantine-only candidates.",
        ),
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Also print the complete plan JSON.")
    ] = False,
) -> None:
    """Build a side-effect-free cleanup plan. Canonical data is never a candidate."""
    try:
        plan = build_plan(
            root,
            older_than_days=older_than,
            include_backups=include_backups,
            include_legacy=include_legacy,
        )
        plan_path = write_plan(plan, output)
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    if as_json:
        _json_print(plan)
        return
    console.print(f"Plan: [bold]{plan_path}[/bold]")
    console.print(
        f"Candidates: {plan['candidate_count']} | "
        f"{human_bytes(int(plan['apparent_bytes']))} apparent | "
        f"{human_bytes(int(plan['physical_bytes']))} physical"
    )
    console.print("Canonical Ledgercore-bound data is excluded by design.")


@app.command("apply")
def apply_cleanup(
    plan_file: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, resolve_path=True),
    ],
    action: Annotated[
        str,
        typer.Option("--action", help="quarantine (default) or delete."),
    ] = "quarantine",
    yes: Annotated[
        bool,
        typer.Option("--yes", help="Required for destructive delete."),
    ] = False,
    quarantine_root: Annotated[
        Path | None,
        typer.Option("--quarantine-root", help="Optional quarantine destination root."),
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Apply a reviewed plan after revalidating every candidate fingerprint."""
    if action not in {"quarantine", "delete"}:
        _fail(ValueError("--action must be quarantine or delete"))
    try:
        plan = load_plan(plan_file)
        result = apply_plan(
            plan,
            action=action,  # type: ignore[arg-type]
            yes=yes,
            quarantine_root=quarantine_root,
        )
    except Exception as exc:  # noqa: BLE001
        _fail(exc)
    if as_json:
        _json_print(result)
        return
    console.print(
        f"Applied {result['candidate_count']} candidate(s): "
        f"{human_bytes(int(result['apparent_bytes']))} apparent, "
        f"{human_bytes(int(result['physical_bytes']))} physical"
    )
    console.print(f"Audit record: {result['history_path']}")


@git_app.command("status")
def git_status(
    root: Annotated[
        Path,
        typer.Argument(
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
            help="Git repository root (often the ledger store itself).",
        ),
    ] = Path("."),
    as_json: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Run git count-objects -vH without mutating Git history."""
    result = git_storage_status(root)
    if as_json:
        _json_print(result)
        return
    if not result["available"]:
        console.print(f"Git storage unavailable: {result.get('reason')}")
        raise typer.Exit(1)
    table = Table(title="Git object storage")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    values = result.get("values", {})
    assert isinstance(values, dict)
    for key, value in values.items():
        table.add_row(str(key), str(value))
    console.print(table)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
