#!/usr/bin/env bash
# Run from the repository root. Keep the original verifier and run manifest intact.
set -eu
root="$PWD"
snapshot=$(mktemp -d)
trap 'rm -rf -- "$snapshot"' EXIT
mkdir "$snapshot/v3"
ln -s "$root"/{data,outputs,src,tests,CampusLens_Evaluation_25.csv} "$snapshot/"
ln -s "$root"/v3/outputs "$snapshot/v3/"
for source in v3/*.py; do
    archived="outputs/v3_regression/frozen_source/${source##*/}"
    if [ -f "$archived" ]; then
        source="$archived"
    fi
    ln -s "$root/$source" "$snapshot/v3/"
done
(cd "$snapshot" && "$root/.venv/bin/python" outputs/v3_regression/verify.py)
sha256sum --check docs/release.sha256
