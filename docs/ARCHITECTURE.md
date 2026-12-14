# Architecture

## Scope

Ledgerclean coordinates store-wide maintenance but does not own downstream record
semantics. Ledgercore owns storage identity and layout. Tool-specific cleanup should be
provided by the owning tool through public APIs or provider plugins.

## MVP layers

```text
CLI (Typer/Rich/JSON)
        |
        +-- store.py      Ledgercore marker discovery and diagnostics
        +-- fs.py         safe measurement and fingerprints
        +-- planner.py    reviewed plans and apply/quarantine
        +-- gitinfo.py    read-only Git object inspection
```

## Trust model

The external store marker (`.ledger-store.toml`) proves that a root is intended to be a
Ledgerwerk external store. Ledgercore's `.ledger-project.toml` parser is authoritative for
mount identity, while directory shape only scopes which markers are inspected; directory
names alone are not ownership proof.

A canonical external mount has the form:

```text
<store>/<tool>/<project_uuid>/<mount>
```

and its binding must agree on tool, project UUID, mount, and `storage = "external"`.

Active discovery inspects markers only at
`<store>/<tool>/<project_uuid>/<mount>/.ledger-project.toml`, with Ledgercore token-shaped
tool and mount names and a UUID-shaped project directory. It does not follow symlinks or
recurse below a mount slot. A mount is trusted only when its parsed binding agrees with the
slot identity and declares `storage = "external"`. Markers in backups, legacy trees,
retained migration/staging artifacts, or nested payload are ignored for active validation,
but ignoring them does not make their paths safe to delete. `projects` lists only these
active canonical mounts.

## Cleanup model

The MVP recognizes only two cleanup categories:

### Backup candidate

A direct child of a top-level backup container (`*-backups`, `*_backups`, or
`backups`) whose newest contained mtime is older than the requested threshold.

Allowed actions: `quarantine`, `delete`.

### Legacy candidate

A top-level directory matching a known historical naming pattern and not proven
canonical through a current binding.

Allowed action: `quarantine` only.

Canonical mount trees are never cleanup candidates.

## Plan/apply contract

Planning records:

- store root;
- category and relative path;
- usage estimate;
- allowed actions;
- filesystem fingerprint.

Apply validates all candidates before the first mutation. It rejects missing paths,
symlinks, path traversal, changed fingerprints, and actions that were not permitted by
the plan.

The fingerprint includes paths, sizes, mtimes, directory structure, and file content for
files up to 64 MiB. Larger files use size and mtime metadata to avoid unexpectedly
hashing multi-gigabyte artifacts in the MVP.

## Provider direction

A later provider API should look approximately like:

```python
class MaintenanceProvider(Protocol):
    name: str

    def inspect(self, context: StoreContext) -> ProviderInventory: ...
    def plan(self, context: StoreContext, policy: Policy) -> ProviderPlan: ...
    def validate(self, context: StoreContext) -> ProviderValidation: ...
```

Providers should be registered by entry point rather than by importing private modules.
Taskledger is the first target because its public maintenance API already performs
reference-aware garbage-collection previews.

Do not infer tool-owned staging or backup semantics from private directory names. Those cleanup rules belong behind the owning tool's public provider API.
