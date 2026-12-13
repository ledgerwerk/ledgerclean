from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

from ledgercore import read_storage_binding, validate_external_store
from ledgercore.errors import StorageBindingError

from ledgerclean.fs import scan_usage
from ledgerclean.models import EntryKind, Finding, MountInfo, StoreEntry

LEGACY_TOP_LEVEL_NAMES = frozenset(
    {
        "task",
        "plan",
        "release",
        "review",
        "work",
        "flow",
        "coverage",
        "covledger",
    }
)
_METADATA_NAMES = frozenset({".ledger-store.toml", ".ledger-store", "README.md"})


def normalize_root(root: Path) -> Path:
    return root.expanduser().resolve()


def validate_store(root: Path) -> Path:
    root = normalize_root(root)
    validate_external_store(root)
    return root


def _marker_paths(root: Path) -> list[Path]:
    markers: list[Path] = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        kept: list[str] = []
        for name in dirnames:
            child = current_path / name
            if child.is_symlink() or name == ".git":
                continue
            kept.append(name)
        dirnames[:] = kept
        if ".ledger-project.toml" in filenames:
            marker = current_path / ".ledger-project.toml"
            if not marker.is_symlink():
                markers.append(marker)
    return markers


def discover_mounts(root: Path) -> list[MountInfo]:
    root = validate_store(root)
    result: list[MountInfo] = []
    for marker in _marker_paths(root):
        mount_path = marker.parent
        relative = mount_path.relative_to(root).as_posix()
        try:
            binding = read_storage_binding(marker)
        except StorageBindingError as exc:
            result.append(
                MountInfo(
                    marker=marker,
                    path=mount_path,
                    relative_path=relative,
                    project_uuid=None,
                    project_name=None,
                    tool=None,
                    mount=None,
                    storage=None,
                    canonical_path=False,
                    usage=scan_usage(mount_path),
                    error=str(exc),
                )
            )
            continue

        expected = root / binding.tool / binding.project_uuid / binding.mount
        canonical = binding.storage == "external" and mount_path.resolve(
            strict=False
        ) == expected.resolve(strict=False)
        result.append(
            MountInfo(
                marker=marker,
                path=mount_path,
                relative_path=relative,
                project_uuid=binding.project_uuid,
                project_name=binding.project_name,
                tool=binding.tool,
                mount=binding.mount,
                storage=binding.storage,
                canonical_path=canonical,
                usage=scan_usage(mount_path),
            )
        )
    return sorted(result, key=lambda item: item.relative_path)


def classify_top_level(
    path: Path,
    *,
    tool_binding_counts: Counter[str],
) -> EntryKind:
    name = path.name
    if name == ".git":
        return "git"
    if name in _METADATA_NAMES:
        return "metadata"
    if path.is_dir() and tool_binding_counts.get(name, 0) > 0:
        return "canonical"
    lower = name.lower()
    if path.is_dir() and (
        lower.endswith(("-backups", "_backups")) or lower == "backups"
    ):
        return "backup"
    if path.is_dir() and lower in LEGACY_TOP_LEVEL_NAMES:
        return "legacy"
    return "unknown"


def inventory_store(root: Path) -> list[StoreEntry]:
    root = validate_store(root)
    mounts = discover_mounts(root)
    binding_counts: Counter[str] = Counter(
        mount.tool for mount in mounts if mount.valid and mount.tool is not None
    )
    result: list[StoreEntry] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if child.is_symlink():
            kind = "unknown"
        else:
            kind = classify_top_level(child, tool_binding_counts=binding_counts)
        result.append(
            StoreEntry(
                path=child,
                relative_path=child.relative_to(root).as_posix(),
                kind=kind,
                usage=scan_usage(child),
                binding_count=binding_counts.get(child.name, 0),
            )
        )
    return result


def doctor(root: Path) -> list[Finding]:
    root = normalize_root(root)
    findings: list[Finding] = []
    try:
        validate_external_store(root)
    except StorageBindingError as exc:
        return [Finding("error", "store-marker-invalid", str(exc), root)]

    mounts = discover_mounts(root)
    if not mounts:
        findings.append(
            Finding(
                "warning",
                "no-bindings",
                "No .ledger-project.toml mount bindings were discovered.",
                root,
            )
        )
    for mount in mounts:
        if mount.error is not None:
            findings.append(
                Finding("error", "binding-invalid", mount.error, mount.marker)
            )
        elif mount.storage != "external":
            findings.append(
                Finding(
                    "error",
                    "binding-storage-mismatch",
                    f"External store contains binding with storage={mount.storage!r}.",
                    mount.marker,
                )
            )
        elif not mount.canonical_path:
            findings.append(
                Finding(
                    "warning",
                    "binding-noncanonical-path",
                    "Binding is valid but not located at "
                    "<root>/<tool>/<project_uuid>/<mount>.",
                    mount.path,
                )
            )

    for entry in inventory_store(root):
        if entry.path.is_symlink():
            findings.append(
                Finding(
                    "error",
                    "top-level-symlink",
                    "Top-level symlinks are never cleanup candidates.",
                    entry.path,
                )
            )
        elif entry.kind == "legacy":
            findings.append(
                Finding(
                    "warning",
                    "legacy-top-level",
                    "Directory looks like legacy Ledgerwerk storage; "
                    "review before quarantine.",
                    entry.path,
                )
            )
        elif entry.kind == "backup":
            findings.append(
                Finding(
                    "info",
                    "backup-top-level",
                    "Backup container found; ledgerclean can plan age-based cleanup "
                    "of its direct children.",
                    entry.path,
                )
            )
        elif entry.kind == "unknown" and entry.path.name not in {".gitignore"}:
            findings.append(
                Finding(
                    "warning",
                    "unknown-top-level",
                    "Path is not proven canonical by a Ledgercore binding marker.",
                    entry.path,
                )
            )

    if not findings:
        findings.append(Finding("info", "healthy", "No issues detected.", root))
    return findings
