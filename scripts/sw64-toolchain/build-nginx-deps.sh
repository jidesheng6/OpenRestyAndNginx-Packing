#!/usr/bin/env bash
# Sourced by the shared Linux nginx builder; only the SW64 branch uses this.
set -euo pipefail
target=$($CC -dumpmachine)
host_triplet=$(gcc -dumpmachine)
AR="${CROSS_COMPILE}ar"
RANLIB="${CROSS_COMPILE}ranlib"
NM="${CROSS_COMPILE}nm"
export AR RANLIB NM
export CFLAGS="-O2 -fPIC"
export CPPFLAGS=""
export LDFLAGS=""
CROSS_DEPS="$DEPS_DIR/sw64-static"
mkdir -p "$CROSS_DEPS"

# Autoconf archives can predate the SW64 config.sub port. Recognize the actual
# target explicitly, while preserving all other canonicalization behavior.
for source in "$DEPS_DIR/libxcrypt-$XCRYPT_VERSION" "$DEPS_DIR/pcre2-$PCRE2_VERSION"; do
  find "$source" -name config.sub -type f -print0 | while IFS= read -r -d '' file; do
    python3 - "$file" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]);s=p.read_text();first,rest=s.split('\n',1)
p.write_text(first+'\ncase "$1" in sw_64-sunway-linux-gnu) echo "$1"; exit 0 ;; esac\n'+rest)
PY
  done
done

echo '==> Cross-building static libxcrypt'
(
  cd "$DEPS_DIR/libxcrypt-$XCRYPT_VERSION"
  ./configure --build="$host_triplet" --host="$target" --prefix="$CROSS_DEPS" \
    --libdir="$CROSS_DEPS/lib" --disable-shared --enable-static CC="$CC"
  make -j"$JOBS"
  make install
)
echo '==> Cross-building static PCRE2 (JIT unavailable for SW64)'
(
  cd "$DEPS_DIR/pcre2-$PCRE2_VERSION"
  ./configure --build="$host_triplet" --host="$target" --prefix="$CROSS_DEPS" \
    --libdir="$CROSS_DEPS/lib" --disable-shared --enable-static --disable-jit \
    --disable-pcre2grep-jit --disable-pcre2-16 --disable-pcre2-32 CC="$CC"
  make -j"$JOBS"
  make install
)
echo '==> Cross-building static zlib'
(
  cd "$DEPS_DIR/zlib-$ZLIB_VERSION"
  CC="$CC" ./configure --static --prefix="$CROSS_DEPS" --libdir="$CROSS_DEPS/lib"
  make -j"$JOBS"
  make install
)
echo '==> Cross-building static OpenSSL (portable C implementation)'
(
  cd "$DEPS_DIR/openssl-$OPENSSL_VERSION"
  CROSS_COMPILE= CC="$CC" ./Configure linux-generic64 no-asm no-shared no-tests no-docs \
    --prefix="$CROSS_DEPS" --libdir=lib
  make -j"$JOBS" CROSS_COMPILE=
  make install_sw CROSS_COMPILE=
)
for lib in libcrypt.a libpcre2-8.a libz.a libssl.a libcrypto.a; do
  test -s "$CROSS_DEPS/lib/$lib"
done
