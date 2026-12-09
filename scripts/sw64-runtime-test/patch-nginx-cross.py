"""SW64 patch nginx cross build and validation helpers."""

import argparse
from pathlib import Path


def main() -> None:
    """Parse command arguments and execute the requested validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    args = parser.parse_args()
    root = Path(args.source)

    def replace(name: str, old: str, new: str) -> None:
        """Replace exactly one known upstream source fragment or reject drift."""
        p = root / name
        s = p.read_text()
        if s.count(old) != 1:
            raise RuntimeError("Unexpected upstream source: " + name)
        p.write_text(s.replace(old, new))

    replace(
        "configure",
        "    NGX_SYSTEM=$NGX_PLATFORM\n    NGX_MACHINE=i386",
        "    NGX_SYSTEM=Linux\n    NGX_RELEASE=4.19.90\n    NGX_MACHINE=sw_64",
    )
    replace(
        "auto/feature",
        "ngx_found=no\n",
        'ngx_found=no\ncase "$ngx_feature_run:$ngx_feature_name:$ngx_feature" in\n    yes::"C compiler" | \\\n    yes:NGX_HAVE_GCC_ATOMIC:* | \\\n    yes:NGX_HAVE_C99_VARIADIC_MACROS:* | \\\n    yes:NGX_HAVE_GCC_VARIADIC_MACROS:* | \\\n    yes:NGX_HAVE_MAP_ANON:* | \\\n    yes:NGX_HAVE_EPOLL:*)\n        echo "[cross: compile/link only; UOS runtime required]" >> $NGX_AUTOCONF_ERR\n        ngx_feature_run=no\n    ;;\n    yes:* | value:* | bug:*)\n        echo " disabled in cross smoke build (runtime probe deferred)"\n        return\n    ;;\nesac\n',
    )
    replace(
        "auto/types/sizeof",
        '    printf("%d", (int) sizeof($ngx_type));',
        '    _Static_assert(sizeof($ngx_type) == $ngx_candidate_size, "size probe");',
    )
    replace("auto/types/sizeof", "ngx_size=\n", "ngx_size=\nfor ngx_candidate_size in 4 8; do\n")
    replace(
        "auto/types/sizeof",
        '    ngx_size=`$NGX_AUTOTEST`\n    echo " $ngx_size bytes"\nfi',
        '    ngx_size=$ngx_candidate_size\n    echo " $ngx_size bytes (target compile-time assertion)"\n    break\nfi\ndone',
    )
    (root / "auto/endianness").write_text(
        'echo "checking target byte order by compile-time assertion"\ncat > $NGX_AUTOTEST.c <<\'END\'\n#if !defined(__BYTE_ORDER__) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__\n#error SW64 smoke requires little endian\n#endif\nint main(void) { return 0; }\nEND\nngx_test="$CC $CC_TEST_FLAGS $CC_AUX_FLAGS -o $NGX_AUTOTEST $NGX_AUTOTEST.c $NGX_LD_OPT"\nif eval "$ngx_test >> $NGX_AUTOCONF_ERR 2>&1"; then\n    have=NGX_HAVE_LITTLE_ENDIAN . auto/have\nelse\n    echo "Target byte-order assertion failed"; exit 1\nfi\nrm -f $NGX_AUTOTEST*\n'
    )
    replace("auto/os/linux", "uname -r", "printf '4.19.90'")
    p = root / "src/os/unix/ngx_files.h"
    s = p.read_text()
    for old, new, count in [
        ("(sb)->st_blocks * 512", "((off_t) (sb)->st_blocks * 512)", 3),
        ("(dir)->info.st_blocks * 512", "((off_t) (dir)->info.st_blocks * 512)", 1),
    ]:
        if s.count(old) != count:
            raise RuntimeError("Unexpected st_blocks expressions")
        s = s.replace(old, new)
    p.write_text(s)
    print("Applied explicit Nginx cross-configuration adaptations")


if __name__ == "__main__":
    main()
