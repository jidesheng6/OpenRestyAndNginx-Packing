#!/usr/bin/env bash
set -euo pipefail
source /work/scripts/sw64-toolchain/profile-env.sh
test ! -d /build || { echo 'Relocation test must run without original /build' >&2; exit 1; }
OUTPUT=/work/dist/sw64-toolchain
archive="$OUTPUT/sw64-public-gcc12-linux-x86_64.tar.gz"
hash=$(sha256sum "$archive");hash=${hash%% *}
runtime=/work/scripts/sw64-runtime-test
# Recipes use /work as their self-contained working directory. Mount the kit's
# runtime recipe there inside this container using a temporary layout instead of
# any local Windows path or previously installed SDK.
layout=$(mktemp -d /tmp/sw64-runtime-layout.XXXXXX)
cp -a "$runtime/." "$layout/"
cp -a /work/scripts/sw64-common "$layout/common"
# build-local.sh accepts a relocatable work root, shared with the local entry.
export WORK_ROOT="$layout"
export OUTPUT_DIR="$OUTPUT"
export SDK_ARCHIVE="$archive"
export EXPECTED_SDK_SHA256="$hash"
bash "$layout/build-local.sh"
cd "$OUTPUT"
sha256sum sw64-public-gcc12-linux-x86_64.tar.gz sw64-toolchain-source-inputs.tar.gz hello-sw64 >> SHA256SUMS
cp /work/docs/SW64.md "$OUTPUT/README.md"
cp /work/.cache/sw64-toolchain/SOURCE-VERIFICATION.json "$OUTPUT/SOURCE-VERIFICATION.json"
printf 'TARGET_PROFILE=%s\nCPU=sw6b\nUOS/Kylin execution=NOT RUN\n' "$TARGET_PROFILE" > "$OUTPUT/TARGET-PROFILE.txt"
echo 'PASS: SDK relocation, SW64 toolchain/Nginx cross-build, RPM/tar/ZIP checks.'

