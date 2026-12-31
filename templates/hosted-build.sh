#!/usr/bin/env bash
# Copy into ci/hosted-build.sh in a trusted project, then adapt ci/profile.json.
set -euo pipefail
: "${CI_TOOLKIT_DIR:?Set CI_TOOLKIT_DIR to a trusted pinned ci-workflows checkout}"
: "${CI_OUTPUT_DIR:?Set CI_OUTPUT_DIR outside the source tree}"
: "${CI_RUNNER_OS:?Set CI_RUNNER_OS to Linux, Windows, or macOS}"
root=$(cd "$(dirname "$0")/.." && pwd)
exec python "$CI_TOOLKIT_DIR/scripts/profile.py" run --root "$root" --manifest "$root/ci/profile.json" --out "$CI_OUTPUT_DIR" --os "$CI_RUNNER_OS"
