# ledgerclean

Safe inventory, diagnostics, and reviewed cleanup planning for Ledgerwerk external stores.

`ledgerclean` is deliberately conservative. Ledgercore ownership markers are authoritative,
and canonical data is discovered through `.ledger-store.toml` and `.ledger-project.toml`,
not through directory-name guesses. The MVP never proposes deletion of Ledgercore-bound
canonical mounts.

Ledgerclean validates active external bindings only at canonical Ledgercore external-mount
slots (`<store>/<tool>/<project_uuid>/<mount>`). Markers inside backups, legacy trees,
retained migration artifacts, or nested payload are outside active binding discovery.
Ignoring those markers does not make their paths safe to delete. The `projects` command
lists only trusted canonical external mounts, not every marker physically under the store.

## MVP goals

- show apparent and allocated disk usage per top-level store entry;
- discover Ledgercore-owned mounts by project UUID, tool, mount, and storage kind;
- find the largest files without following symlinks;
- diagnose invalid, legacy-looking, backup, unknown, and non-canonical paths;
- create reviewed JSON cleanup plans;
- quarantine legacy-looking directories only when explicitly requested;
- quarantine or delete **aged backup children** after fingerprint revalidation;
- inspect Git object storage separately with `git count-objects -vH`;
- emit JSON for coding agents and automation.

This is intentionally not yet a universal garbage collector for Taskledger, Planledger,
Verdictledger, Releaseledger, or other tools. Tool-owned canonical cleanup belongs behind
explicit provider APIs in a later version. Tool-owned staging or backup cleanup must use a
public provider API rather than filename heuristics.

## Safety model

The MVP follows these rules:

1. A valid Ledgercore external-store marker is required before store operations.
2. `.ledger-project.toml` bindings are parsed through Ledgercore.
3. Trusted active canonical external mounts are never cleanup candidates.
4. Symlinks are not followed and are never cleanup candidates.
5. `plan` is side-effect free except for writing its JSON plan file.
6. `apply` re-fingerprints all candidates before the first mutation.
7. Legacy-looking directories are quarantine-only in the MVP.
8. Backup deletion requires both a reviewed plan and `--yes`.
9. Git history is never rewritten.

## Installation

Development install after unpacking into a new repository:

```bash
git init
git add .
git commit -m "Initial ledgerclean MVP"
python -m pip install -e '.[dev]'
```

The repository uses a flat package layout; there is no `src/` directory.
Versioning is dynamic through `setuptools-scm` and Git tags.

## Quick start

From the Ledgerwerk external store, for example `~/src/ledger/ledger`:

```bash
ledgerclean status .
ledgerclean projects .
ledgerclean largest . --limit 30
ledgerclean doctor .
ledgerclean git status .
```

Machine-readable forms:

```bash
ledgerclean status . --json
ledgerclean projects . --json
ledgerclean doctor . --json
```

### Build a cleanup plan

By default only direct children of top-level backup containers such as
`taskledger-backups/` are considered, and only when their newest file is older than the
retention threshold:

```bash
ledgerclean plan . --older-than 90 --output cleanup.json
cat cleanup.json
```

To additionally flag top-level legacy-looking directories (`task`, `plan`, `release`,
`review`, `work`, `flow`, `coverage`) for **quarantine only**:

```bash
ledgerclean plan . \
  --older-than 90 \
  --include-legacy \
  --output cleanup.json
```

### Apply a reviewed plan

Reversible default:

```bash
ledgerclean apply cleanup.json --action quarantine
```

Optional explicit quarantine destination:

```bash
ledgerclean apply cleanup.json \
  --action quarantine \
  --quarantine-root ~/ledger-quarantine
```

Destructive deletion is only allowed for candidates whose plan explicitly permits it.
In the MVP that means aged backup children, never legacy or canonical data:

```bash
ledgerclean apply cleanup.json --action delete --yes
```

Each apply run writes an audit JSON record below the platform state directory for
`ledgerclean`.

## What classification means

`status` classifies only the store's direct children:

- `canonical`: contains one or more trusted active canonical external mounts;
- `backup`: backup container by conservative naming rule;
- `legacy`: known old top-level naming pattern, but not proven obsolete;
- `git`: `.git` metadata;
- `metadata`: store marker/readme files;
- `unknown`: anything not proven by a binding or explicit rule.

`legacy` does **not** mean safe to delete. It means "review this path".

## Git storage

Working-tree cleanup does not remove historical Git objects. Inspect them separately:

```bash
ledgerclean git status .
```

The MVP does not run `git gc`, `git filter-repo`, or rewrite history.

## Proposed next steps

The next useful increment is a provider interface so downstream tools can expose their
own safe maintenance semantics. Taskledger should be first because it already has a
reference-aware maintenance API. A future provider can translate Taskledger's own GC
preview into Ledgerclean plans rather than reimplementing Taskledger internals.

Other follow-ups:

- project/workspace discovery outside the external store;
- provider entry points (`ledgerclean.providers`);
- Taskledger maintenance provider;
- migration-journal-aware backup retirement;
- restore command for quarantined runs;
- budget/reporting policy in a config file;
- optional archive/compaction workflow for completed task history.

## Development

```bash
python -m pip install -e '.[dev]'
pytest
ruff check .
mypy ledgerclean
```

Build:

```bash
python -m build
```

Tag releases to derive the version:

```bash
git tag v0.1.0
python -m build
```

## License

Apache License 2.0. See `LICENSE`.
