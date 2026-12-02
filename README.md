# HANZIVA FileLedger

Hand off a report, dataset, or build with a record of every file. FileLedger makes a deterministic SHA-256 manifest on the sender's machine, then tells the recipient exactly which files are missing, extra, or modified. The CLI runs offline with Python 3.11 or newer on macOS or Linux.

[Compare two sample manifests in your browser](https://yhqt-code.github.io/hanziva-bundlediff/?example=1) to see how the digests expose a same-size edit.

## Use FileLedger in your browser

Select one folder to create and download a FileLedger SHA-256 manifest. Add a trusted reference manifest to check the received folder. Try the built-in sample to see how the check reports a same-size edit. [Open the browser tool](https://yhqt-code.github.io/hanziva-bundlediff/folders/)

The browser hashes only the files its picker exposes, locally on your device. Each folder supports up to 1,000 files, 32 MiB per file and 256 MiB total. Use the CLI to detect symlinks and special files.

## See a handoff in under a minute

Run this from the checkout with Python 3.11 or newer. The demo needs no installation and works on a temporary copy of the bundled report.

```sh
sh examples/verify-delivery.sh
```

The first check verifies the recipient's untouched copy. Then the demo renames a file and edits the CSV without changing its size. FileLedger reports the three differences.

```text
HANZIVA FileLedger · delivery walkthrough
Sender: build a manifest for two files
Recipient: check the received copy
Verified 2 files.
Recipient: check again after a rename and a same-size CSV edit
{
  "missing": [
    "overview.txt"
  ],
  "extra": [
    "received-note.txt"
  ],
  "modified": [
    "reports/items.csv"
  ]
}
```

## Install

### Homebrew

```sh
brew install yhqt-code/hanziva/fileledger
fileledger --help
```

[HANZIVA Homebrew tap](https://github.com/YHQT-code/homebrew-hanziva)

### Python

Use Python 3.11 or newer on macOS or Linux from a checkout or an extracted source distribution.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

The installed tool uses only the Python standard library. It accepts both `fileledger` and `python -m hanziva_fileledger`.

## Verify your own delivery

Send the manifest alongside the directory. The recipient can verify a copy even after moving it to a different path.

```sh
fileledger build ./delivery -o ./delivery.manifest.json
fileledger check ./received-delivery ./delivery.manifest.json --json
```

Keep the manifest outside both copies. You can regenerate it after confirming an intentional change to the delivery.

## Command reference

```text
fileledger build ROOT [-o MANIFEST]
fileledger check ROOT MANIFEST [--json]
```

- `build` writes the manifest to standard output by default. `-o -` is equivalent. A named manifest is written atomically in an existing directory outside `ROOT`. Keep shell redirections outside `ROOT` as well.
- `check` accepts `-` for a manifest on standard input. Its default output is a summary or one line per difference. `--json` produces the three sorted path arrays shown above.
- Exit status `0` means the build succeeded or the check matched. Status `1` means the check found differences. Status `2` means an invocation, filesystem, or manifest error. Errors go to standard error.

## Manifest format and scope

A manifest is UTF-8 JSON with a `format` of `hanziva-fileledger/v1` and a `files` array. Each entry has a slash-separated relative `path`, a byte `size`, and a lowercase hexadecimal `sha256`. The generated JSON is sorted by the path and contains no timestamps or absolute roots. Files are read incrementally. File entries are held in memory for sorting and comparison.

FileLedger includes hidden files. It checks regular file contents and names. A rename appears as a missing path plus an extra path. Empty directories, permissions, ownership, and timestamps are outside its scope. Names are normalized to Unicode NFC. Case collisions, common nonportable filename forms, symbolic links, and special files cause the scan to fail with status 2. A symlink used as `ROOT` also fails. The operating system resolves the ancestors of the explicitly supplied root path.

Tree access requires descriptor-relative, no-follow operations. FileLedger 0.1 supports macOS and Linux and refuses to scan on Windows. Use a quiescent directory when building or checking a manifest. Metadata checks catch many concurrent edits. The result does not provide a filesystem snapshot. SHA-256 verifies contents relative to a trusted manifest. A manifest delivered with the payload can itself be replaced, so obtain it from a trusted channel when authenticity matters.

## Develop

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

HANZIVA FileLedger is an independent HANZIVA Labs project under the [MIT license](LICENSE).
