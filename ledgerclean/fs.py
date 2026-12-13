from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ledgerclean.models import DiskUsage, FileInfo

_HASH_CONTENT_LIMIT = 64 * 1024 * 1024


def physical_bytes(stat_result: os.stat_result) -> int:
    blocks = getattr(stat_result, "st_blocks", None)
    if blocks is None:
        return stat_result.st_size
    return int(blocks) * 512


def _safe_stat(path: Path) -> os.stat_result | None:
    try:
        return path.stat(follow_symlinks=False)
    except (FileNotFoundError, PermissionError, OSError):
        return None


def scan_usage(path: Path) -> DiskUsage:
    """Measure a path without following symlinks."""
    path = Path(path)
    if path.is_symlink():
        return DiskUsage()
    if path.is_file():
        stat_result = _safe_stat(path)
        if stat_result is None:
            return DiskUsage()
        return DiskUsage(
            apparent_bytes=stat_result.st_size,
            physical_bytes=physical_bytes(stat_result),
            files=1,
            latest_mtime_ns=stat_result.st_mtime_ns,
        )
    if not path.is_dir():
        return DiskUsage()

    root_stat = _safe_stat(path)
    apparent = 0
    physical = 0 if root_stat is None else physical_bytes(root_stat)
    files = 0
    directories = 1
    latest = 0 if root_stat is None else root_stat.st_mtime_ns
    for current, dirnames, filenames in os.walk(path, followlinks=False):
        current_path = Path(current)
        kept_dirs: list[str] = []
        for name in dirnames:
            child = current_path / name
            if child.is_symlink():
                continue
            kept_dirs.append(name)
            directories += 1
            stat_result = _safe_stat(child)
            if stat_result is not None:
                physical += physical_bytes(stat_result)
                latest = max(latest, stat_result.st_mtime_ns)
        dirnames[:] = kept_dirs
        for name in filenames:
            child = current_path / name
            if child.is_symlink():
                continue
            stat_result = _safe_stat(child)
            if stat_result is None or not child.is_file():
                continue
            apparent += stat_result.st_size
            physical += physical_bytes(stat_result)
            files += 1
            latest = max(latest, stat_result.st_mtime_ns)
    return DiskUsage(
        apparent_bytes=apparent,
        physical_bytes=physical,
        files=files,
        directories=directories,
        latest_mtime_ns=latest,
    )


def iter_regular_files(root: Path, *, include_git: bool = False) -> list[FileInfo]:
    result: list[FileInfo] = []
    root = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        filtered: list[str] = []
        for name in dirnames:
            child = current_path / name
            if child.is_symlink():
                continue
            if not include_git and child == root / ".git":
                continue
            filtered.append(name)
        dirnames[:] = filtered
        for name in filenames:
            child = current_path / name
            if child.is_symlink():
                continue
            stat_result = _safe_stat(child)
            if stat_result is None or not child.is_file():
                continue
            result.append(
                FileInfo(
                    path=child,
                    relative_path=child.relative_to(root).as_posix(),
                    apparent_bytes=stat_result.st_size,
                    physical_bytes=physical_bytes(stat_result),
                    mtime_ns=stat_result.st_mtime_ns,
                )
            )
    return result


def newest_mtime_ns(path: Path) -> int:
    return scan_usage(path).latest_mtime_ns


def fingerprint_path(path: Path) -> str:
    """Create a deterministic safety fingerprint without following symlinks.

    Files up to 64 MiB are content hashed. Larger files are represented by path,
    size and mtime. The fingerprint is intended to detect changes between plan and
    apply; it is not a content-addressed storage identifier.
    """
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f"refusing to fingerprint symlink: {path}")
    path = path.resolve(strict=True)

    digest = hashlib.sha256()

    def feed(text: str) -> None:
        digest.update(text.encode("utf-8", errors="surrogateescape"))
        digest.update(b"\0")

    if path.is_file():
        stat_result = path.stat(follow_symlinks=False)
        feed("F")
        feed(path.name)
        feed(str(stat_result.st_size))
        feed(str(stat_result.st_mtime_ns))
        if stat_result.st_size <= _HASH_CONTENT_LIMIT:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        return digest.hexdigest()

    if not path.is_dir():
        raise ValueError(f"unsupported candidate path: {path}")

    root_stat = path.stat(follow_symlinks=False)
    feed(f"D:{root_stat.st_mtime_ns}")
    for current, dirnames, filenames in os.walk(path, followlinks=False):
        current_path = Path(current)
        safe_dirs: list[str] = []
        for name in sorted(dirnames):
            child = current_path / name
            if child.is_symlink():
                raise ValueError(f"refusing candidate containing symlink: {child}")
            safe_dirs.append(name)
            stat_result = child.stat(follow_symlinks=False)
            rel = child.relative_to(path).as_posix()
            feed(f"D:{rel}:{stat_result.st_mtime_ns}")
        dirnames[:] = safe_dirs
        for name in sorted(filenames):
            child = current_path / name
            if child.is_symlink():
                raise ValueError(f"refusing candidate containing symlink: {child}")
            stat_result = child.stat(follow_symlinks=False)
            rel = child.relative_to(path).as_posix()
            feed(f"F:{rel}:{stat_result.st_size}:{stat_result.st_mtime_ns}")
            if stat_result.st_size <= _HASH_CONTENT_LIMIT:
                with child.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
    return digest.hexdigest()


def is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=True))
    except (ValueError, OSError, RuntimeError):
        return False
    return True
