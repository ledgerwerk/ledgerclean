from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

EntryKind = Literal[
    "canonical",
    "backup",
    "legacy",
    "git",
    "metadata",
    "unknown",
]
Severity = Literal["info", "warning", "error"]
CandidateCategory = Literal["backup", "legacy"]
CandidateAction = Literal["quarantine", "delete"]


@dataclass(frozen=True, slots=True)
class DiskUsage:
    apparent_bytes: int = 0
    physical_bytes: int = 0
    files: int = 0
    directories: int = 0
    latest_mtime_ns: int = 0

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StoreEntry:
    path: Path
    relative_path: str
    kind: EntryKind
    usage: DiskUsage
    binding_count: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "relative_path": self.relative_path,
            "kind": self.kind,
            "usage": self.usage.to_dict(),
            "binding_count": self.binding_count,
        }


@dataclass(frozen=True, slots=True)
class MountInfo:
    marker: Path
    path: Path
    relative_path: str
    project_uuid: str | None
    project_name: str | None
    tool: str | None
    mount: str | None
    storage: str | None
    canonical_path: bool
    usage: DiskUsage
    error: str | None = None

    @property
    def valid(self) -> bool:
        return self.error is None

    @property
    def active_external(self) -> bool:
        return self.error is None and self.storage == "external" and self.canonical_path

    def to_dict(self) -> dict[str, object]:
        return {
            "marker": str(self.marker),
            "path": str(self.path),
            "relative_path": self.relative_path,
            "project_uuid": self.project_uuid,
            "project_name": self.project_name,
            "tool": self.tool,
            "mount": self.mount,
            "storage": self.storage,
            "canonical_path": self.canonical_path,
            "usage": self.usage.to_dict(),
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    code: str
    message: str
    path: Path | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "path": None if self.path is None else str(self.path),
        }


@dataclass(frozen=True, slots=True)
class FileInfo:
    path: Path
    relative_path: str
    apparent_bytes: int
    physical_bytes: int
    mtime_ns: int

    def to_dict(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "relative_path": self.relative_path,
            "apparent_bytes": self.apparent_bytes,
            "physical_bytes": self.physical_bytes,
            "mtime_ns": self.mtime_ns,
        }


@dataclass(frozen=True, slots=True)
class CleanupCandidate:
    candidate_id: str
    path: Path
    relative_path: str
    category: CandidateCategory
    allowed_actions: tuple[CandidateAction, ...]
    reason: str
    usage: DiskUsage
    fingerprint: str
    newest_mtime_ns: int

    def to_dict(self) -> dict[str, object]:
        return {
            "candidate_id": self.candidate_id,
            "path": str(self.path),
            "relative_path": self.relative_path,
            "category": self.category,
            "allowed_actions": list(self.allowed_actions),
            "reason": self.reason,
            "usage": self.usage.to_dict(),
            "fingerprint": self.fingerprint,
            "newest_mtime_ns": self.newest_mtime_ns,
        }
