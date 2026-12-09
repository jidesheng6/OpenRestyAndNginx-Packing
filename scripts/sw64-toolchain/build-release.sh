#!/usr/bin/env bash
# Use the main Linux nginx builder and its existing packaging templates.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
cd "$root"
source scripts/sw64-toolchain/profile-env.sh
version=${NGINX_VERSION:-1.31.10}
source scripts/nginx-artifact-names.sh
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid Nginx version' >&2; exit 2; }
sdk_archive="$root/dist/sw64-toolchain/sw64-public-gcc12-linux-x86_64.tar.gz"
test -s "$sdk_archive"
out="$root/dist/sw64-release/$TARGET_PROFILE"
mkdir -p "$out"
# New container checks SDK relocation and keeps the original /build unavailable.
docker run --rm -i --mount "type=bind,source=$root,target=/work" \
  -e "TARGET_PROFILE=$TARGET_PROFILE" -e "NGINX_VERSION=$version" -e "NGINX_CHANNEL=$NGINX_CHANNEL" -e "JOBS=${JOBS:-2}" \
  sw64-toolchain-ci:local bash -s <<'CONTAINER'
set -euo pipefail
source /work/scripts/sw64-toolchain/profile-env.sh
mkdir -p /tmp/release-sdk
tar -xzf /work/dist/sw64-toolchain/sw64-public-gcc12-linux-x86_64.tar.gz -C /tmp/release-sdk
export CROSS_COMPILE=/tmp/release-sdk/sdk/bin/$SW64_TARGET-
export SW64_CC=/tmp/release-sdk/sdk/bin/sw64-cc
export SW64_SYSROOT=/tmp/release-sdk/sdk/$SW64_TARGET/sysroot
export ARCH=sw64
export BUILD_ROOT=/tmp/nginx-release
export DIST_DIR=/work/dist/sw64-release/$TARGET_PROFILE
bash /work/scripts/build-nginx.sh
python3 /work/scripts/sw64-toolchain/verify-release.py \
  --dist "$DIST_DIR" --build "$BUILD_ROOT" --version "$NGINX_VERSION" --channel "$NGINX_CHANNEL"
cp "$BUILD_ROOT/nginx-readelf.txt" /work/dist/sw64-toolchain/release-readelf.txt
cp "$BUILD_ROOT/nginx-runtime-deps.json" /work/dist/sw64-toolchain/release-runtime-deps.json
cd "$DIST_DIR"
sha256sum "nginx-$NGINX_CHANNEL-$NGINX_VERSION-1.sw_64.rpm" "nginx-$NGINX_CHANNEL-$NGINX_VERSION-1_sw64.deb" \
  "nginx-$NGINX_CHANNEL-$NGINX_VERSION-linux-sw64.tar.gz" > SHA256SUMS
CONTAINER
