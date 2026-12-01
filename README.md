# HANZIVA FileLedger

FileLedger builds and checks SHA-256 manifests for directory deliveries. Use it to verify a copied archive, an exported report bundle, or a batch of generated assets offline. The manifest lists file sizes and digests in path order. A check reports files that are missing, extra, or modified.

## Install

Use Python 3.11 or newer on macOS or Linux from a checkout or an extracted source distribution.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

The installed tool uses only the Python standard library. It accepts both `fileledger` and `python -m hanziva_fileledger`.

## Verify a sample delivery

Run these commands from the project directory. They create a manifest beside a temporary copy of the synthetic payload.

```sh
demo="$(mktemp -d)"
cp -R examples/payload "$demo/payload"
fileledger build "$demo/payload" -o "$demo/manifest.json"
fileledger check "$demo/payload" "$demo/manifest.json"
printf '\nP-003,2\n' >> "$demo/payload/reports/items.csv"
fileledger check "$demo/payload" "$demo/manifest.json" --json
```

The first check prints `Verified 2 files.` The second check prints the following JSON and exits with status 1.

```json
{
  "missing": [],
  "extra": [],
  "modified": ["reports/items.csv"]
}
```

For a delivery, build from the directory you plan to send. Keep the manifest outside that directory and send it alongside the files. Verify the received directory against the sender's manifest.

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
