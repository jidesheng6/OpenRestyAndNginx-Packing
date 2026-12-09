#!/usr/bin/env bash
# Experimental bootstrap from public source. No target-server changes.
set -euo pipefail
trap 'printf "\nFAILED at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR
cd /work
source /work/scripts/sw64-toolchain/profile-env.sh
JOBS=${JOBS:-2}
TARGET="$SW64_TARGET"
SOURCES=/work/.cache/sw64-toolchain
OUTPUT=/work/dist/sw64-toolchain
# The launcher mounts a native Linux Docker volume at /build. Windows bind
# mounts can merge kernel headers such as xt_CONNMARK.h and xt_connmark.h.
test -d /build || { echo 'Mount the Linux build volume at /build.' >&2; exit 2; }
RESUMING=0
if [[ -n "${RESUME_RUN:-}" ]]; then
    [[ "$RESUME_RUN" =~ ^run-[0-9]{8}-[0-9]{6}-[0-9]+$ ]] || { echo 'Invalid RESUME_RUN' >&2; exit 2; }
    RUN_DIR="/build/$RESUME_RUN"
    for required in gcc-12.3.0/gcc/config/sw_64/linux-elf.h build-gcc/Makefile build-gcc/gcc/xgcc build-gcc/gcc/cc1 sdk/bin/sw_64-sunway-linux-gnu-as sdk/bin/sw_64-sunway-linux-gnu-ld; do
        test -f "$RUN_DIR/$required" || { echo "Cannot resume: missing $RUN_DIR/$required" >&2; exit 2; }
    done
    RESUMING=1
    printf '==> Resuming existing build without re-extracting: %s\n' "$RUN_DIR"
else
    RUN_DIR="/build/run-$(date -u +%Y%m%d-%H%M%S)-$$"
fi
PREFIX="$RUN_DIR/sdk"
SYSROOT="$PREFIX/$TARGET/sysroot"
mkdir -p "$RUN_DIR" "$SYSROOT" "$OUTPUT"
export LC_ALL=C
printf '==> Checking downloaded input checksums\n'
# Accept both LF and Windows CRLF in the checksum list; hash source bytes unchanged.
(cd "$SOURCES" && tr -d '\r' < SHA256SUMS | sha256sum -c -)
if [[ "$RESUMING" = 0 ]]; then
printf '==> Extracting target UOS RPMs into a Linux-volume sysroot (not installing them)\n'
while read -r package_name; do
    package="$SOURCES/$package_name"
    printf 'Extracting %s\n' "$(basename "$package")"
    (cd "$SYSROOT" && rpm2cpio "$package" | cpio -idmu --quiet --no-absolute-filenames)
done < <(python3 -c 'import json; print("\n".join(e["name"] for e in json.load(open("/work/.cache/sw64-toolchain/ACTIVE-SOURCE-MANIFEST.json")) if e["name"].endswith(".rpm")))')
test -f "$SYSROOT/usr/include/stdio.h"
test -f "$SYSROOT/usr/include/linux/version.h"
test -f "$SYSROOT$TARGET_CRT_DIR/crt1.o"
# The public GCC port searches lib64. The legacy Kylin sysroot uses lib.
# Add build-time search aliases inside this isolated sysroot only.
if [[ "$TARGET_PROFILE" = kylin-glibc228 ]]; then
    test ! -e "$SYSROOT/lib64" && ln -s lib "$SYSROOT/lib64"
    test ! -e "$SYSROOT/usr/lib64" && ln -s lib "$SYSROOT/usr/lib64"
fi
# Absolute symlinks inside a sysroot must not resolve against the x86 host.
python3 - "$SYSROOT" <<'PY'
import os, sys
from pathlib import Path
root = Path(sys.argv[1])
for base, dirs, files in os.walk(str(root), followlinks=False):
    for name in dirs + files:
        p = Path(base) / name
        if p.is_symlink():
            link = os.readlink(str(p))
            if link.startswith('/'):
                p.unlink()
                p.symlink_to(os.path.relpath(str(root / link.lstrip('/')), str(p.parent)))
PY
# UOS uel20.8a uses /lib for the loader and /lib64 for libc.
test -f "$SYSROOT$TARGET_LOADER"
# Confirm the case-distinct kernel headers survived extraction independently.
test -f "$SYSROOT/usr/include/linux/netfilter/xt_CONNMARK.h"
test -f "$SYSROOT/usr/include/linux/netfilter/xt_connmark.h"
if cmp -s "$SYSROOT/usr/include/linux/netfilter/xt_CONNMARK.h" "$SYSROOT/usr/include/linux/netfilter/xt_connmark.h"; then
    echo 'Kernel header case collision: refusing an invalid sysroot.' >&2
    exit 1
fi
printf '==> Preparing binutils 2.41 + SW64 port\n'
tar -xJf "$SOURCES/binutils-2.41.tar.xz" -C "$RUN_DIR"
(
    cd "$RUN_DIR/binutils-2.41"
    git apply -C2 --whitespace=nowarn "$SOURCES/Sw64-binutils-Add-Sw64-support.patch"
)
mkdir "$RUN_DIR/build-binutils"
(
    cd "$RUN_DIR/build-binutils"
    ../binutils-2.41/configure CFLAGS='-O2' CXXFLAGS='-O2' --target="$TARGET" --prefix="$PREFIX" \
      --with-sysroot="$SYSROOT" --with-cpu=sw6b --disable-nls --disable-werror --disable-gold \
      --disable-gprofng --disable-multilib
    make -j"$JOBS"
    make install
)
printf '==> Preparing GCC 12.3.0 + SW64 port\n'
tar -xJf "$SOURCES/gcc-12.3.0.tar.xz" -C "$RUN_DIR"
(
    cd "$RUN_DIR/gcc-12.3.0"
    for patch_file in "$SOURCES"/00*.patch; do
        printf 'Applying %s\n' "$patch_file"
        git apply -C2 --whitespace=nowarn "$patch_file"
    done
    # The public GCC port's final patch targets openEuler's /lib64 loader.
    # Match the actual UOS RPM and its libc.so linker script instead.
    python3 - <<'PY'
from pathlib import Path
import os
path = Path('gcc/config/sw_64/linux-elf.h')
text = path.read_text()
old = '"/lib64/ld-linux-sw-64.so.2"'
if not text.count(old) == 1:
    raise ValueError('Unexpected GCC loader definition; refusing silent rewrite')
path.write_text(text.replace(old, '"' + os.environ['TARGET_LOADER'] + '"'))
PY
)
fi
export PATH="$PREFIX/bin:$PATH"
printf '==> Current disk usage\n'
du -sh "$RUN_DIR"/*
df -h /build /work
# The public GAS port sets SW_CPU_STRING_DEFAULT directly from --with-cpu.
# Without it every ordinary invocation fails before assembling any input.
ASSEMBLER_FIX_MARKER="$RUN_DIR/.assembler-default-sw6b-fixed"
if [[ "$RESUMING" = 1 && ! -f "$ASSEMBLER_FIX_MARKER" ]]; then
    printf '==> Repairing binutils default CPU in the existing build directory\n'
    test -f "$RUN_DIR/build-binutils/Makefile"
    (
        cd "$RUN_DIR/build-binutils"
        ../binutils-2.41/configure --target="$TARGET" --prefix="$PREFIX" \
          --with-sysroot="$SYSROOT" --with-cpu=sw6b --disable-nls --disable-werror \
          --disable-gold --disable-gprofng --disable-multilib
        make -j"$JOBS"
        # Explicitly recheck GAS's generated config to replace the empty CPU.
        (
            cd gas
            python3 - <<'PY'
from pathlib import Path
import shlex, subprocess
args = shlex.split(subprocess.check_output(['./config.status', '--config'], universal_newlines=True))
args = [arg for arg in args if not arg.startswith('--with-cpu=')]
configure = Path('../../binutils-2.41/gas/configure').resolve()
subprocess.check_call(['/bin/bash', str(configure)] + args + ['--with-cpu=sw6b'])
PY
        )
        grep -Eq '^#define SW_CPU_STRING_DEFAULT "sw6b"' gas/config.h
        make -j"$JOBS" all-gas
        make install
    )
fi
printf '==> Checking real assembler explicit-relocation support\n'
cat > "$RUN_DIR/check-explicit-relocs.s" <<'ASM'
        .set nomacro
        .text
        ext0b $3, $2, $3 !lituse_bytoff!1
        ldl $2, a($29) !literal!1
        ldl $4, b($29) !literal!2
        ldl_u $3, 0($2) !lituse_base!1
        ldl $27, f($29) !literal!5
        call $26, ($27), f !lituse_jsr!5
        ldih $29, 0($26) !gpdisp!3
        ldi $0, c($29) !gprel
        ldih $1, d($29) !gprelhigh
        ldi $1, d($1) !gprellow
        ldi $29, 0($29) !gpdisp!3
ASM
"$TARGET-as" -o "$RUN_DIR/check-explicit-relocs.o" "$RUN_DIR/check-explicit-relocs.s"
if [[ ! -f "$ASSEMBLER_FIX_MARKER" ]]; then
    printf '==> Removing stale GCC assembler feature cache entries (backup kept)\n'
    python3 - "$RUN_DIR/build-gcc/gcc/config.cache" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
if path.is_file():
    data = path.read_bytes()
    backup = path.with_name('config.cache.before-assembler-fix')
    if not backup.exists():
        backup.write_bytes(data)
    prefixes = (b'gcc_cv_as=', b'gcc_cv_as_', b'ac_cv_path_gcc_cv_as=')
    lines = data.splitlines(keepends=True)
    selected = [line for line in lines if not line.startswith(prefixes)]
    path.write_bytes(b''.join(selected))
    print('Removed {} stale entries'.format(len(lines) - len(selected)))
PY
    touch "$ASSEMBLER_FIX_MARKER"
fi
# This backend accepts sw6a/sw6b/sw4d/sw8a; configure also allowed the invalid
# generic name sw6. Validate the existing compiler before incremental repair.
if [[ "$RESUMING" = 1 ]]; then
    printf '==> Checking existing compiler accepts -mcpu=sw6b\n'
    "$RUN_DIR/build-gcc/gcc/xgcc" -B"$RUN_DIR/build-gcc/gcc/" -mcpu=sw6b -xc -nostdinc /dev/null -S -o /dev/null
    grep -Fq '"/lib/ld-linux-sw-64.so.2"' "$RUN_DIR/gcc-12.3.0/gcc/config/sw_64/linux-elf.h"
fi
mkdir -p "$RUN_DIR/build-gcc"
(
    cd "$RUN_DIR/build-gcc"
    host_flags=()
    # Keep the previous flags on resume to reuse objects. Fresh builds omit
    # debug information to reduce intermediate and installed-tool sizes.
    if [[ "$RESUMING" = 0 ]]; then
        host_flags=("CFLAGS=-O2" "CXXFLAGS=-O2")
    fi
    printf '==> Configuring GCC default CPU as sw6b\n'
    ../gcc-12.3.0/configure --target="$TARGET" --prefix="$PREFIX" \
      --with-sysroot="$SYSROOT" --with-native-system-header-dir=/usr/include \
      --with-as="$PREFIX/bin/$TARGET-as" --with-ld="$PREFIX/bin/$TARGET-ld" \
      --with-cpu=sw6b --enable-languages=c --enable-checking=release \
      --disable-bootstrap --disable-multilib --disable-nls \
      --disable-libsanitizer --disable-libquadmath --disable-libssp \
      --disable-libgomp --disable-libatomic --disable-libstdcxx --without-isl \
      "${host_flags[@]}"
    make configure-gcc
    (cd gcc && ./config.status --recheck && ./config.status)
    grep -Eq '^#define HAVE_AS_EXPLICIT_RELOCS 1' gcc/auto-host.h || {
        echo 'Assembler feature detection still failed; stopping before GCC rebuild.' >&2
        cp gcc/config.log "$OUTPUT/gcc-assembler-config-failure.log"
        exit 1
    }
    make -j"$JOBS" all-gcc
    make install-gcc
    # Do not reuse target runtime objects compiled while assembler features
    # such as TLS and explicit relocs were incorrectly disabled.
    if [[ -f "$TARGET/libgcc/Makefile" && ! -f "$RUN_DIR/.libgcc-cleaned-after-as-fix" ]]; then
        make -C "$TARGET/libgcc" clean
        touch "$RUN_DIR/.libgcc-cleaned-after-as-fix"
    fi
    make -j"$JOBS" all-target-libgcc
    make install-target-libgcc
)
printf '==> Compiling a SW64 test executable (not running it on x86)\n'
cat > "$RUN_DIR/hello.c" <<'C'
#include <stdio.h>
int main(void) { puts("SW64 cross compiler test"); return 0; }
C
"$TARGET-gcc" --sysroot="$SYSROOT" -O2 "$RUN_DIR/hello.c" -o "$RUN_DIR/hello-sw64"
"$TARGET-gcc" --version | tee "$OUTPUT/gcc-version.txt"
"$TARGET-gcc" -dumpmachine | tee "$OUTPUT/gcc-target.txt"
"$TARGET-readelf" -h -l -d -V "$RUN_DIR/hello-sw64" > "$OUTPUT/hello-readelf.txt"
python3 - "$RUN_DIR/hello-sw64" <<'PY'
from pathlib import Path
import struct, sys, os
data = Path(sys.argv[1]).read_bytes()
if not data[:6] == b'\x7fELF\x02\x01':
    raise ValueError('Not ELF64 little-endian')
if not struct.unpack_from('<H', data, 18)[0] == 39190:
    raise ValueError('Not SW64 ELF')
phoff = struct.unpack_from('<Q', data, 32)[0]
phsize, phnum = struct.unpack_from('<HH', data, 54)
interpreters = []
for i in range(phnum):
    kind, flags, offset, vaddr, paddr, filesz, memsz, align = struct.unpack_from('<IIQQQQQQ', data, phoff + i * phsize)
    if kind == 3:
        interpreters.append(data[offset:offset + filesz].rstrip(b'\x00'))
if not interpreters == [os.environ['TARGET_LOADER'].encode()]:
    raise ValueError(interpreters)
print('PASS: ELF64 little-endian, SW64, profile loader', interpreters)
PY
cp "$RUN_DIR/hello-sw64" "$OUTPUT/"
cp "$SOURCES/ACTIVE-SOURCE-MANIFEST.json" "$PREFIX/SOURCE-MANIFEST.json"
cp "$SOURCES/SOURCE-VERIFICATION.json" "$PREFIX/SOURCE-VERIFICATION.json"
printf 'TARGET_PROFILE=%s\nSW64_CPU=%s\nTARGET_LOADER=%s\n' "$TARGET_PROFILE" "$SW64_CPU" "$TARGET_LOADER" > "$PREFIX/TARGET-PROFILE.txt"
install -m 755 /work/scripts/sw64-common/sw64-cc "$PREFIX/bin/sw64-cc"
cp -a /work/scripts/sw64-common "$PREFIX/common"
mkdir -p "$PREFIX/recipes" "$PREFIX/licenses"
cp -a /work/scripts/sw64-toolchain/. "$PREFIX/recipes/"
cp "$RUN_DIR/gcc-12.3.0/COPYING3" "$PREFIX/licenses/GCC-COPYING3"
cp "$RUN_DIR/gcc-12.3.0/COPYING.RUNTIME" "$PREFIX/licenses/GCC-COPYING.RUNTIME"
cp "$RUN_DIR/binutils-2.41/COPYING3" "$PREFIX/licenses/binutils-COPYING3"
tar -C "$RUN_DIR" -czf "$OUTPUT/sw64-public-gcc12-linux-x86_64.tar.gz" sdk
tar -czf "$OUTPUT/sw64-toolchain-source-inputs.tar.gz" \
    -C /work .cache/sw64-toolchain scripts/sw64-toolchain scripts/sw64-runtime-test scripts/sw64-common
(
    cd "$OUTPUT"
    sha256sum sw64-public-gcc12-linux-x86_64.tar.gz sw64-toolchain-source-inputs.tar.gz hello-sw64 > SHA256SUMS
)
printf '\nPASS: Cross compiler built and test program linked.\n'
printf 'SDK: %s/sw64-public-gcc12-linux-x86_64.tar.gz\n' "$OUTPUT"
printf 'This is a toolchain bootstrap result, not an Nginx RPM or a target runtime test.\n'
