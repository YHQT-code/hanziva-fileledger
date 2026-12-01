"""Manifest validation and descriptor-relative tree inventory."""

import hashlib
import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

FORMAT = "hanziva-fileledger/v1"
SHA256 = re.compile(r"[0-9a-f]{64}")
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{device}{number}" for device in ("COM", "LPT") for number in "123456789¹²³"
}


class LedgerError(ValueError):
    """An unsafe tree or invalid manifest."""


@dataclass(frozen=True)
class FileRecord:
    size: int
    sha256: str


def portable_component(name: str) -> str:
    normalized = unicodedata.normalize("NFC", name)
    device_name = normalized.split(".", 1)[0].rstrip().upper()
    if (
        not normalized
        or normalized in {".", ".."}
        or normalized.endswith((" ", "."))
        or device_name in RESERVED
        or any(
            char in '<>:"/\\|?*' or unicodedata.category(char) in {"Cc", "Cs"}
            for char in normalized
        )
    ):
        raise LedgerError(f"nonportable filename component {name!r}")
    return normalized


def _object_without_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise LedgerError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def load_manifest(stream: TextIO) -> dict[str, FileRecord]:
    try:
        manifest = json.load(stream, object_pairs_hook=_object_without_duplicates)
    except LedgerError:
        raise
    except (ValueError, RecursionError) as exc:
        raise LedgerError(f"invalid manifest JSON: {exc}") from exc

    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"format", "files"}
        or manifest["format"] != FORMAT
        or not isinstance(manifest["files"], list)
    ):
        raise LedgerError(f"expected a {FORMAT} manifest with a files array")

    files: dict[str, FileRecord] = {}
    path_index: dict[tuple[str, ...], tuple[str, bool]] = {}
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}:
            raise LedgerError("each file requires path, size, and sha256")
        path, size, digest = entry["path"], entry["size"], entry["sha256"]
        if not isinstance(path, str):
            raise LedgerError("file path must be a string")
        if type(size) is not int or size < 0:
            raise LedgerError(f"invalid size for {path!r}")
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            raise LedgerError(f"invalid SHA-256 for {path!r}")

        parts = path.split("/")
        folded: list[str] = []
        for index, part in enumerate(parts):
            normalized = portable_component(part)
            if normalized != part:
                raise LedgerError(f"path must be in Unicode NFC: {path!r}")
            folded.append(part.casefold())
            key = tuple(folded)
            is_file = index == len(parts) - 1
            previous = path_index.get(key)
            if previous is not None and (previous != (part, False) or is_file):
                raise LedgerError(f"duplicate, colliding, or conflicting path {path!r}")
            path_index[key] = (part, is_file)

        files[path] = FileRecord(size, digest)
    return files


def manifest_json(files: dict[str, FileRecord]) -> str:
    manifest = {
        "format": FORMAT,
        "files": [
            {"path": path, "size": record.size, "sha256": record.sha256}
            for path, record in sorted(files.items())
        ],
    }
    return json.dumps(manifest, indent=2) + "\n"


def compare(
    expected: dict[str, FileRecord], actual: dict[str, FileRecord]
) -> dict[str, list[str]]:
    return {
        "missing": sorted(expected.keys() - actual.keys()),
        "extra": sorted(actual.keys() - expected.keys()),
        "modified": sorted(
            path for path in expected.keys() & actual.keys() if expected[path] != actual[path]
        ),
    }


def require_supported_filesystem() -> None:
    if not (
        os.scandir in os.supports_fd
        and os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and os.stat in os.supports_follow_symlinks
        and all(hasattr(os, flag) for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"))
    ):
        raise LedgerError("this platform lacks required descriptor-relative, no-follow file access")


def _fingerprint(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _require_unchanged(
    before: os.stat_result, after: os.stat_result, path: str
) -> None:
    if _fingerprint(before) != _fingerprint(after):
        raise LedgerError(f"tree changed while reading {path!r}")


def _hash_file(parent: int, name: str, path: str, before: os.stat_result) -> FileRecord:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        _require_unchanged(before, opened, path)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _require_unchanged(opened, os.fstat(stream.fileno()), path)
    return FileRecord(opened.st_size, digest)


def _walk(parent: int, prefix: str, files: dict[str, FileRecord]) -> None:
    with os.scandir(parent) as listing:
        names = sorted(entry.name for entry in listing)
    seen: set[str] = set()
    for name in names:
        component = portable_component(name)
        path = f"{prefix}/{component}" if prefix else component
        key = component.casefold()
        if key in seen:
            raise LedgerError(f"case or Unicode name collision at {path!r}")
        seen.add(key)

        try:
            before = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if stat.S_ISDIR(before.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                try:
                    _require_unchanged(before, os.fstat(child), path)
                    _walk(child, path, files)
                    _require_unchanged(before, os.fstat(child), path)
                finally:
                    os.close(child)
            elif stat.S_ISREG(before.st_mode):
                files[path] = _hash_file(parent, name, path, before)
            else:
                raise LedgerError(f"expected a regular file or directory at {path!r}")
            after = os.stat(name, dir_fd=parent, follow_symlinks=False)
            _require_unchanged(before, after, path)
        except OSError as exc:
            raise LedgerError(f"cannot read {path!r}: {exc.strerror}") from exc


def inventory(root: Path) -> dict[str, FileRecord]:
    files: dict[str, FileRecord] = {}
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        opened = os.fstat(fd)
        _walk(fd, "", files)
        _require_unchanged(opened, os.fstat(fd), str(root))
        _require_unchanged(opened, root.lstat(), str(root))
    finally:
        os.close(fd)
    return files
