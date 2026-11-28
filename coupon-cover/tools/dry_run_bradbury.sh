#!/usr/bin/env bash
# Dry run of tools/live_bradbury.py (run b1) against a fake Bradbury that runs the packed GenVM v0.6 build in
# genlayer-test's direct mode, on a virtual clock (tools/dryrun/test_live_bradbury_dry.py). Sends nothing.
#
#   tools/dry_run_bradbury.sh /path/to/venv-with-genlayer-test-0.30.0rc2
set -euo pipefail
VENV="${1:?path to a virtualenv with genlayer-test 0.30.0rc2}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
(cd "$ROOT" && tar --exclude=node_modules -cf - contracts tests tools bradbury pages gltest.config.yaml) | tar -xf - -C "$TMP"
cp "$TMP/tests/conftest_v6.py" "$TMP/tests/direct/conftest.py"
cd "$TMP"
GENVM_VERSION="${GENVM_VERSION:-v0.6.0-rc17}" PYTHONPATH=. "$VENV/bin/python" -m pytest tools/dryrun -q -s -p no:cacheprovider "${@:2}"
