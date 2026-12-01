import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


FORMAT = "hanziva-fileledger/v1"


def entry(path, content):
    return {
        "path": path,
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


@unittest.skipUnless(os.name == "posix", "FileLedger 0.1 requires POSIX traversal")
class FileLedgerCLI(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = self.base / "payload"
        self.root.mkdir()

    def run_cli(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, "-m", "hanziva_fileledger", *map(str, args)],
            input=stdin,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=False,
        )

    def test_build_is_deterministic_and_disk_manifest_checks(self):
        manifest = self.base / "manifest.json"
        (self.root / "z.txt").write_bytes(b"last\n")
        nested = self.root / "folder"
        nested.mkdir()
        first = nested / "first.txt"
        first.write_bytes(b"first\x00")

        build = self.run_cli("build", self.root, "-o", manifest)
        self.assertEqual(build.returncode, 0, build.stderr)
        self.assertEqual(
            json.loads(manifest.read_bytes()),
            {
                "format": FORMAT,
                "files": [
                    entry("folder/first.txt", b"first\x00"),
                    entry("z.txt", b"last\n"),
                ],
            },
        )

        os.utime(first, (1_700_000_000, 1_700_000_000))
        rebuild = self.run_cli("build", self.root)
        self.assertEqual(rebuild.returncode, 0, rebuild.stderr)
        self.assertEqual(rebuild.stdout, manifest.read_text(encoding="utf-8"))

        check = self.run_cli("check", self.root, manifest, "--json")
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertEqual(json.loads(check.stdout), {"missing": [], "extra": [], "modified": []})

    def test_check_reports_changes_when_manifest_is_read_from_stdin(self):
        (self.root / "keep.txt").write_bytes(b"same")
        (self.root / "remove.txt").write_bytes(b"old")
        (self.root / "edit.txt").write_bytes(b"123")
        build = self.run_cli("build", self.root, "-o", "-")
        self.assertEqual(build.returncode, 0, build.stderr)

        (self.root / "remove.txt").unlink()
        (self.root / "edit.txt").write_bytes(b"456")
        (self.root / "add.txt").write_bytes(b"new")
        check = self.run_cli("check", self.root, "-", "--json", stdin=build.stdout)

        self.assertEqual(check.returncode, 1, check.stderr)
        self.assertEqual(
            json.loads(check.stdout),
            {"missing": ["remove.txt"], "extra": ["add.txt"], "modified": ["edit.txt"]},
        )

    def test_rejects_output_inside_tree_including_parent_alias(self):
        nested = self.root / "nested"
        nested.mkdir()
        alias = self.base / "alias"
        alias.symlink_to(nested, target_is_directory=True)

        for location in (nested, alias):
            with self.subTest(location=location):
                result = self.run_cli("build", self.root, "-o", location / "manifest.json")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse((nested / "manifest.json").exists())

    def test_rejects_output_inside_case_aliased_root(self):
        alias = self.root.with_name(self.root.name.upper())
        if not alias.is_dir() or not alias.samefile(self.root):
            self.skipTest("case aliases are unavailable on this filesystem")
        destination = alias / "manifest.json"
        result = self.run_cli("build", self.root, "-o", destination)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(destination.exists())

    def test_rejects_symlinked_file_preserving_existing_manifest(self):
        manifest = self.base / "manifest.json"
        manifest.write_bytes(b"previous contents\n")
        target = self.base / "external.txt"
        target.write_bytes(b"external file\n")
        (self.root / "alias.txt").symlink_to(target)

        result = self.run_cli("build", self.root, "-o", manifest)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(manifest.read_bytes(), b"previous contents\n")

    def test_rejects_symlinked_directories_inside_tree_or_as_root(self):
        external = self.base / "external"
        external.mkdir()
        (external / "file.txt").write_bytes(b"external file\n")
        alias = self.root / "alias"
        alias.symlink_to(external, target_is_directory=True)

        for root in (self.root, alias):
            with self.subTest(root=root):
                result = self.run_cli("build", root)
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_rejects_fifo_without_opening_its_contents(self):
        os.mkfifo(self.root / "queue")
        result = self.run_cli("build", self.root)
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_rejects_unportable_and_duplicate_manifest_paths(self):
        for paths in (
            ["../outside.txt"],
            ["/outside.txt"],
            ["folder\\outside.txt"],
            ["folder//outside.txt"],
            ["CON.txt"],
            ["same.txt", "same.txt"],
            ["Note.txt", "note.txt"],
            ["Reports/first.txt", "reports/last.txt"],
            ["file.txt", "file.txt/child.txt"],
        ):
            with self.subTest(paths=paths):
                manifest = json.dumps(
                    {"format": FORMAT, "files": [entry(path, b"") for path in paths]}
                )
                result = self.run_cli("check", self.root, "-", "--json", stdin=manifest)
                self.assertEqual(result.returncode, 2, result.stderr)


if __name__ == "__main__":
    unittest.main()
