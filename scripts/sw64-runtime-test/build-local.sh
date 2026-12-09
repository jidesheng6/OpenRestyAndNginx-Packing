#!/usr/bin/env bash
# Linux x86 host only. Never execute UOS binaries in this container.
set -euo pipefail
trap 'task_exit=$?; printf "\nFAILED at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2; if [[ -n "${OUT:-}" ]]; then printf "Build FAILED; partial artifacts are not a completed delivery. UOS runtime: NOT RUN.\n" > "$OUT/VALIDATION-STATUS.txt"; fi; exit "$task_exit"' ERR
WORK_ROOT=${WORK_ROOT:-/work}
export COMMON_ROOT=${COMMON_ROOT:-/work/scripts/sw64-common}
cd "$WORK_ROOT"
[[ "$(uname -m)" = x86_64 ]]
JOBS=${JOBS:-2}
[[ "$JOBS" =~ ^[1-8]$ ]]
OUT=/work/dist
OUT=${OUTPUT_DIR:-$OUT}
ARCHIVE=${SDK_ARCHIVE:-/input-sdk/toolchain.tar.gz}
SDK_HASH=${EXPECTED_SDK_SHA256:-2ee960bf6b11b7658fd635625fcb4019334fd68c23a0e402d9661c95ee19f70b}
export TARGET_PROFILE=${TARGET_PROFILE:-uos-glibc234}
case "$TARGET_PROFILE" in
    uos-glibc234) export GLIBC_MIN_DEP='glibc >= 2.34' ;;
    kylin-glibc228) export GLIBC_MIN_DEP='glibc >= 2.28' ;;
    *) echo 'Unknown TARGET_PROFILE' >&2; exit 2 ;;
esac
mkdir -p "$OUT"
printf 'Build IN PROGRESS; existing artifacts may be from earlier attempts. UOS runtime: NOT RUN.\n' > "$OUT/VALIDATION-STATUS.txt"
# Invalidate the previous delivery manifest before producing any new files.
rm -f "$OUT/SHA256SUMS"
(cd input && sha256sum -c SHA256SUMS)
printf '%s  %s\n' "$SDK_HASH" "$ARCHIVE" | sha256sum -c -
# Ephemeral Linux filesystem is removed with the --rm container.
scratch=$(mktemp -d /tmp/sw64-local.XXXXXX)
tar -xzf "$ARCHIVE" -C "$scratch"
SDK="$scratch/sdk"
install -m 755 "$COMMON_ROOT/sw64-cc" "$SDK/bin/sw64-cc"
CC="$SDK/bin/sw64-cc"
READELF="$SDK/bin/sw_64-sunway-linux-gnu-readelf"
tar -xzf input/nfpm_2.49.0_Linux_x86_64.tar.gz -C "$scratch" nfpm
chmod 755 "$scratch/nfpm"
mkdir -p "$scratch/smoke"
export SMOKE_BUILD="$scratch/smoke"
gcc -O2 -Wall -Wextra -Werror -fPIC -shared helper.c -o "$SMOKE_BUILD/libsw64-smoke.so"
gcc -O2 -Wall -Wextra -Werror -pthread smoke.c -Wl,-rpath,'$ORIGIN' -ldl -o "$SMOKE_BUILD/host-smoke"
"$SMOKE_BUILD/host-smoke" | tee "$OUT/host-smoke.txt"
"$CC" -O2 -Wall -Wextra -Werror -fPIC -shared helper.c -o "$SMOKE_BUILD/libsw64-smoke.so"
"$CC" -O2 -Wall -Wextra -Werror -pthread smoke.c -Wl,-rpath,'$ORIGIN' -ldl -o "$SMOKE_BUILD/sw64-toolchain-smoke"
python3 "$COMMON_ROOT/verify-elf.py" "$SMOKE_BUILD/sw64-toolchain-smoke" "$SMOKE_BUILD/libsw64-smoke.so"
python3 check-runtime-deps.py --sysroot "$SDK/sw_64-sunway-linux-gnu/sysroot" --readelf "$READELF" \
    --out "$OUT/toolchain-runtime-deps.json" "$SMOKE_BUILD/sw64-toolchain-smoke" "$SMOKE_BUILD/libsw64-smoke.so"
"$READELF" -h -l -d -V "$SMOKE_BUILD/sw64-toolchain-smoke" > "$OUT/toolchain-smoke-readelf.txt"
"$scratch/nfpm" package --config nfpm.yaml --packager rpm --target "$OUT/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm"
# Package only the two target files, excluding the x86 host self-test.
SMOKE_STAGE="$scratch/smoke-stage"
mkdir "$SMOKE_STAGE"
install -m 755 "$SMOKE_BUILD/sw64-toolchain-smoke" "$SMOKE_BUILD/libsw64-smoke.so" "$SMOKE_STAGE/"
python3 pack-and-verify.py --stage "$SMOKE_STAGE" --name sw64-toolchain-smoke \
    --rpm "$OUT/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm" --out "$OUT"
rpms=("$OUT/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm")
if [[ "${SKIP_NGINX:-0}" != 1 ]]; then
    tar -xzf input/nginx-1.31.10.tar.gz -C "$scratch"
    SRC="$scratch/nginx-1.31.10"
    python3 patch-nginx-cross.py "$SRC"
    cd "$SRC"
    ./configure --crossbuild=Linux:4.19.90:sw_64 --with-cc="$CC" \
      --build=sw64-isolated-toolchain-test \
      --prefix=/opt/nginx-sw64-smoke \
      --sbin-path=/opt/nginx-sw64-smoke/sbin/nginx \
      --conf-path=/opt/nginx-sw64-smoke/conf/nginx.conf \
      --pid-path=/opt/nginx-sw64-smoke/logs/nginx.pid \
      --lock-path=/opt/nginx-sw64-smoke/logs/nginx.lock \
      --error-log-path=/opt/nginx-sw64-smoke/logs/error.log \
      --http-log-path=/opt/nginx-sw64-smoke/logs/access.log \
      --without-http_rewrite_module --without-http_gzip_module \
      --without-http_auth_basic_module
    cp objs/ngx_auto_config.h "$OUT/nginx-auto-config.h"
    cp objs/autoconf.err "$OUT/nginx-autoconf.log"
    for macro in NGX_HAVE_GCC_ATOMIC NGX_HAVE_MAP_ANON NGX_HAVE_EPOLL NGX_HAVE_LITTLE_ENDIAN; do
        grep -Eq "^#define $macro +1" objs/ngx_auto_config.h || { echo "Missing $macro"; exit 1; }
    done
    make -j"$JOBS"
    ROOT="$scratch/nginx-sw64-smoke"
    mkdir -p "$ROOT/sbin" "$ROOT/conf" "$ROOT/html"
    install -m 755 objs/nginx "$ROOT/sbin/nginx"
    install -m 755 "$WORK_ROOT/test-nginx.sh" "$ROOT/test-nginx.sh"
    install -m 644 LICENSE "$ROOT/LICENSE"
    python3 "$COMMON_ROOT/verify-elf.py" "$ROOT/sbin/nginx"
    python3 "$WORK_ROOT/check-runtime-deps.py" --sysroot "$SDK/sw_64-sunway-linux-gnu/sysroot" --readelf "$READELF" \
        --out "$OUT/nginx-runtime-deps.json" "$ROOT/sbin/nginx"
    "$READELF" -h -l -d -V "$ROOT/sbin/nginx" > "$OUT/nginx-readelf.txt"
    cat > "$ROOT/conf/nginx.conf" <<'CONF'
daemon off;
master_process off;
pid /tmp/nginx-sw64-smoke-manual.pid;
error_log stderr notice;
events { use epoll; worker_connections 64; }
http {
    access_log off;
    default_type text/plain;
    client_body_temp_path /tmp/nginx-sw64-smoke-client;
    proxy_temp_path /tmp/nginx-sw64-smoke-proxy;
    fastcgi_temp_path /tmp/nginx-sw64-smoke-fastcgi;
    uwsgi_temp_path /tmp/nginx-sw64-smoke-uwsgi;
    scgi_temp_path /tmp/nginx-sw64-smoke-scgi;
    server {
        listen 127.0.0.1:18080;
        root /opt/nginx-sw64-smoke/html;
        location / { index index.html; }
    }
}
CONF
    printf 'sw64 nginx smoke ok\n' > "$ROOT/html/index.html"
    export NGINX_SMOKE_ROOT="$ROOT"
    # nFPM expands dependency strings automatically; add crypt only if linked.
    export NGINX_CRYPT_DEP=
    if "$READELF" -d "$ROOT/sbin/nginx" | grep -q 'Shared library: \[libcrypt.so.1\]'; then
        NGINX_CRYPT_DEP=libxcrypt
    fi
    "$scratch/nfpm" package --config "$WORK_ROOT/nfpm-nginx.yaml" --packager rpm \
        --target "$OUT/nginx-sw64-smoke-1.31.10-1.sw_64.rpm"
    python3 "$WORK_ROOT/pack-and-verify.py" --stage "$ROOT" --name nginx-sw64-smoke \
        --rpm "$OUT/nginx-sw64-smoke-1.31.10-1.sw_64.rpm" --out "$OUT"
    rpms+=("$OUT/nginx-sw64-smoke-1.31.10-1.sw_64.rpm")
fi
cd "$WORK_ROOT"
for package in "${rpms[@]}"; do
    python3 audit-rpm.py "$package"
    rpm -K "$package"
done
cp /work/docs/SW64.md "$OUT/SW64.md"
cp input/SOURCE-MANIFEST.json "$OUT/SOURCE-MANIFEST.json"
SDK_HASH="$SDK_HASH" WORK_ROOT="$WORK_ROOT" python3 - "$OUT" "${SKIP_NGINX:-0}" <<'PY'
from pathlib import Path
import hashlib,json,sys,os
root=Path(os.environ['WORK_ROOT'])
names=['build-local.sh','smoke.c','helper.c',
       'patch-nginx-cross.py','pack-and-verify.py','audit-rpm.py','check-runtime-deps.py',
       'nfpm.yaml','nfpm-nginx.yaml','test-nginx.sh','Dockerfile']
record={
    'scope':'toolchain-only' if sys.argv[2]=='1' else 'toolchain-and-nginx',
    'SDK_SHA256':os.environ['SDK_HASH'],
    'target':os.environ['TARGET_PROFILE'],
    'recipe_SHA256':{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names},
    'common_SHA256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(os.environ['COMMON_ROOT']).iterdir() if p.is_file()},
    'UOS_runtime':'NOT RUN',
}
(Path(sys.argv[1])/'BUILD-MANIFEST.json').write_text(json.dumps(record,indent=2))
PY
(cd "$OUT"; sha256sum sw64-toolchain-smoke-0.1.0-1.sw_64.rpm sw64-toolchain-smoke-portable.tar.gz sw64-toolchain-smoke-portable.zip > SHA256SUMS)
if [[ "${SKIP_NGINX:-0}" != 1 ]]; then
    (cd "$OUT"; sha256sum nginx-sw64-smoke-1.31.10-1.sw_64.rpm nginx-sw64-smoke-portable.tar.gz nginx-sw64-smoke-portable.zip >> SHA256SUMS)
fi
(cd "$OUT"; sha256sum BUILD-MANIFEST.json SOURCE-MANIFEST.json >> SHA256SUMS)
scope='toolchain and Nginx'
[[ "${SKIP_NGINX:-0}" != 1 ]] || scope='toolchain only'
printf 'Build scope: %s\nCross compilation, RPM isolation and RPM/tar/ZIP roundtrip checks: PASS\nUOS runtime: NOT RUN\n' "$scope" > "$OUT/VALIDATION-STATUS.txt"
echo 'PASS: local packages produced. Real SW64 runtime still requires UOS testing.'

