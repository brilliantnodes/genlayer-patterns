#!/usr/bin/env bash
# Run CouponCover's direct-mode tests on GenVM v0.6 against the Bradbury build
# (pattern of launch-claim-checker/tools/test_v6_v2.sh). GenVM v0.6.0-rc17 is the version Bradbury Phase 3 runs.
#
#   python3 tools/port_bradbury.py contracts/coupon_cover.py bradbury/build/coupon_cover.py --phase3
#   tools/test_v6.sh /path/to/venv-with-genlayer-test-0.30.0rc2
#
# Same test files as on Studio (GenVM v0.2); a scratch copy swaps in tests/conftest_v6.py.
set -euo pipefail
VENV="${1:?path to a virtualenv with genlayer-test 0.30.0rc2}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
(cd "$ROOT" && tar -cf - contracts tests tools bradbury gltest.config.yaml) | tar -xf - -C "$TMP"
cp "$TMP/tests/conftest_v6.py" "$TMP/tests/direct/conftest.py"
cd "$TMP"
GENVM_VERSION="${GENVM_VERSION:-v0.6.0-rc17}" CC_CONTRACT="${CC_BUILD:-bradbury/build/coupon_cover.py}" PYTHONPATH=. \
  "$VENV/bin/python" -m pytest tests/direct -q -p no:cacheprovider
