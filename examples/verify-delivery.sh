#!/bin/sh
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
scratch=$(mktemp -d "${TMPDIR:-/tmp}/fileledger-demo.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT

fileledger() {
    PYTHONPATH="$here/../src" "${PYTHON:-python3}" -m hanziva_fileledger "$@"
}

cp -R "$here/payload" "$scratch/sent"
cp -R "$scratch/sent" "$scratch/received"

printf '%s\n' 'HANZIVA FileLedger · delivery walkthrough' 'Sender: build a manifest for two files'
fileledger build "$scratch/sent" -o "$scratch/manifest.json"

printf '%s\n' 'Recipient: check the received copy'
fileledger check "$scratch/received" "$scratch/manifest.json"

mv "$scratch/received/overview.txt" "$scratch/received/received-note.txt"
sed 's/P-002,5/P-002,8/' "$scratch/sent/reports/items.csv" > "$scratch/received/reports/items.csv"

printf '%s\n' 'Recipient: check again after a rename and a same-size CSV edit'
status=0
fileledger check "$scratch/received" "$scratch/manifest.json" --json || status=$?
if [ "$status" -ne 1 ]; then
    printf 'Expected differences (exit 1), got exit %s.\n' "$status" >&2
    exit 1
fi
