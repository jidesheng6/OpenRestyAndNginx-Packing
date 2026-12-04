#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
cd "$root"
source scripts/sw64-toolchain/profile-env.sh
JOBS=${JOBS:-2}
[[ "$JOBS" =~ ^[1-8]$ ]] || { echo 'JOBS must be 1..8' >&2; exit 2; }
build_base=${RUNNER_TEMP:-/tmp}/sw64-toolchain-build
mkdir -p "$build_base" dist/sw64-toolchain
# Source downloads are locked and verified before offline compiler containers.
python3 scripts/sw64-toolchain/fetch-sources.py
python3 scripts/sw64-runtime-test/fetch-inputs.py
docker build -t sw64-toolchain-ci:local scripts/sw64-toolchain
docker run --rm --network none \
    --mount "type=bind,source=$root,target=/work" \
    --mount "type=bind,source=$build_base,target=/build" \
    -e "TARGET_PROFILE=$TARGET_PROFILE" -e "JOBS=$JOBS" \
    sw64-toolchain-ci:local bash /work/scripts/sw64-toolchain/build-in-container.sh
# A fresh container without /build verifies relocation and builds packages using
# the identical runtime recipe used by the local Windows launcher.
docker run --rm --network none --mount "type=bind,source=$root,target=/work" \
    -e "TARGET_PROFILE=$TARGET_PROFILE" -e "JOBS=$JOBS" \
    sw64-toolchain-ci:local bash /work/scripts/sw64-toolchain/test-and-package.sh

