# AGENTS.md

## Product boundary

`ledgerclean` is a store-wide maintenance coordinator for Ledgerwerk. It does not own
Taskledger/Planledger/etc. record semantics.

For the MVP:

- Ledgercore markers are authoritative.
- Active external bindings are discovered only in canonical Ledgercore mount slots. Markers
  in backups, legacy trees, retained migration artifacts, and nested payload are ignored for
  active validation, not thereby safe to delete.
- `projects` lists only trusted canonical external mounts, not every marker physically
  under the store.
- Canonical bound mounts are read-only.
- Backup cleanup is limited to aged direct children of explicit backup containers.
- Legacy-looking top-level directories may only be quarantined.
- Never follow symlinks.
- Never rewrite Git history.
- Plan first, validate fingerprints, then mutate.

## Architecture direction

Keep these boundaries:

- `store.py`: external-store discovery, Ledgercore bindings, diagnostics.
- `fs.py`: filesystem measurement and fingerprinting.
- `planner.py`: side-effect-free planning plus reviewed execution.
- `gitinfo.py`: read-only Git storage inspection.
- `cli.py`: presentation only.

The next major feature should be a provider protocol rather than importing downstream
private storage modules. Taskledger is the first provider candidate because it already
has a public reference-aware maintenance API.
Do not add downstream-private filename heuristics for staging or backup cleanup. Tool-owned
cleanup belongs behind its public provider API.

## Packaging constraints

- Apache-2.0.
- Flat package layout; no `src/` directory.
- Dynamic version from Git tags using `setuptools-scm`.
- Python 3.10+ for compatibility with Ledgercore in this starter.
- Typer CLI, Rich human output, stable JSON output.

## Validation

Run before handoff:

```bash
pytest
ruff check .
mypy ledgerclean
```

Destructive behavior needs dedicated tests proving:

- canonical data cannot become a candidate;
- symlinks are rejected;
- paths cannot escape the store root;
- fingerprints are checked before any mutation;
- delete requires explicit confirmation;
- legacy candidates cannot be deleted.
