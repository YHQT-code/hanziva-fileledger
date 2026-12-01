"""Command-line entry point."""

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

from .ledger import (
    LedgerError,
    compare,
    inventory,
    load_manifest,
    manifest_json,
    require_supported_filesystem,
)


def _external_path(root: Path, name: str) -> Path:
    path = Path(name)
    # Resolve the parent only. A manifest link is rejected instead of followed.
    try:
        parent = path.parent.resolve(strict=True)
    except RuntimeError as exc:
        raise LedgerError(f"cannot resolve manifest parent: {exc}") from exc
    destination = parent / path.name
    root_info = root.lstat()
    if not stat.S_ISDIR(root_info.st_mode):
        raise LedgerError(f"ROOT must be a directory: {root}")
    if any(os.path.samestat(root_info, ancestor.stat()) for ancestor in (parent, *parent.parents)):
        raise LedgerError("place the manifest outside ROOT")
    try:
        mode = destination.lstat().st_mode
    except FileNotFoundError:
        return destination
    if not stat.S_ISREG(mode):
        raise LedgerError(f"manifest must be a regular file: {destination}")
    return destination


def _write_atomic(path: Path, contents: str) -> None:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _build(root: Path, output: str) -> int:
    destination = None if output == "-" else _external_path(root, output)
    contents = manifest_json(inventory(root))
    if destination is None:
        sys.stdout.write(contents)
    else:
        _write_atomic(destination, contents)
    return 0


def _check(root: Path, manifest: str, as_json: bool) -> int:
    if manifest == "-":
        expected = load_manifest(sys.stdin)
    else:
        path = _external_path(root, manifest)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise LedgerError(f"manifest must be a regular file: {path}")
            expected = load_manifest(stream)

    changes = compare(expected, inventory(root))
    changed = any(changes.values())
    if as_json:
        print(json.dumps(changes, indent=2))
    elif changed:
        for status, paths in changes.items():
            for path in paths:
                print(f"{status}\t{json.dumps(path, ensure_ascii=False)}")
    else:
        print(f"Verified {len(expected)} files.")
    return int(changed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fileledger", description="Build and check offline SHA-256 file tree manifests."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="inventory files in ROOT")
    build.add_argument("root", metavar="ROOT", type=Path)
    build.add_argument("-o", "--output", metavar="MANIFEST", default="-", help="default: stdout")
    check = commands.add_parser("check", help="compare ROOT against a manifest")
    check.add_argument("root", metavar="ROOT", type=Path)
    check.add_argument("manifest", metavar="MANIFEST", help="use - to read from stdin")
    check.add_argument("--json", action="store_true", help="write changes as JSON")
    args = parser.parse_args(argv)

    try:
        require_supported_filesystem()
        if args.command == "build":
            return _build(args.root, args.output)
        return _check(args.root, args.manifest, args.json)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"fileledger: {exc}", file=sys.stderr)
        return 2
