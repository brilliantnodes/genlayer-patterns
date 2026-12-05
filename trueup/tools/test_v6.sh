#!/usr/bin/env bash
# Run the direct-mode tests on GenVM v0.6 against the Bradbury builds of the contract and the consumer.
#
#   pip install --pre genlayer-test==0.30.0rc2     # in a separate virtualenv
#   tools/test_v6.sh /path/to/that/venv [--phase3]
#
# The build is made from contracts/trueup.py by tools/port_bradbury.py (renames for the v0.6
# SDK, docstrings and comments stripped; the script asserts nothing else changed). The test files are the
# same as on Studio (GenVM v0.2); a scratch copy swaps in tests/conftest_v6.py.
set -euo pipefail
VENV="${1:?path to a virtualenv with genlayer-test 0.30.0rc2}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
python3 "$ROOT/tools/port_bradbury.py" "$ROOT/contracts/trueup.py" "$ROOT/bradbury/trueup.py" ${2:-}
python3 "$ROOT/tools/port_bradbury.py" "$ROOT/examples/consumer/step_up_example.py" "$ROOT/bradbury/step_up_example.py" ${2:-}
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp -r "$ROOT/contracts" "$ROOT/tests" "$ROOT/tools" "$ROOT/bradbury" "$ROOT/examples" "$ROOT/gltest.config.yaml" "$TMP/"
cp "$TMP/tests/conftest_v6.py" "$TMP/tests/direct/conftest.py"
cd "$TMP"
GENVM_VERSION="${GENVM_VERSION:-v0.6.0-rc17}" TU_CONTRACT="bradbury/trueup.py" SU_CONTRACT="bradbury/step_up_example.py" PYTHONPATH=. \
  "$VENV/bin/python" -m pytest tests/direct -q -p no:cacheprovider
