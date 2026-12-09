#!/usr/bin/env bash
# Source this file. Profiles describe actual repositories, not universal SW64.
SW64_COMMON=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../sw64-common" && pwd -P)
eval "$(python3 "$SW64_COMMON/sw64_support.py")"
case "${TARGET_PROFILE:-uos-glibc234}" in
    uos-glibc234)
        export TARGET_PROFILE=uos-glibc234
        export TARGET_LOADER=/lib/ld-linux-sw-64.so.2
        export TARGET_CRT_DIR=/usr/lib64
        ;;
    kylin-glibc228)
        export TARGET_PROFILE=kylin-glibc228
        export TARGET_LOADER=/lib/ld-linux.so.2
        export TARGET_CRT_DIR=/usr/lib
        ;;
    *) echo 'Unknown TARGET_PROFILE' >&2; exit 2 ;;
esac
# Other CPU options are not yet qualified. Do not infer compatibility by name.
export SW64_CPU=sw6b

