"""Nginx 1.31.10 cross checks. Never executes target binaries on the host."""
from pathlib import Path
import sys
root=Path(sys.argv[1])
def replace(name,old,new):
    p=root/name
    s=p.read_text()
    if s.count(old)!=1: raise RuntimeError("Unexpected upstream source: "+name)
    p.write_text(s.replace(old,new))
replace('configure','    NGX_SYSTEM=$NGX_PLATFORM\n    NGX_MACHINE=i386',
        '    NGX_SYSTEM=Linux\n    NGX_RELEASE=4.19.90\n    NGX_MACHINE=sw_64')
# These Linux/compiler facilities are compile+link checked. Their execution
# is deferred to the UOS smoke program and isolated HTTP test.
replace('auto/feature','ngx_found=no\n', '''ngx_found=no
case "$ngx_feature_run:$ngx_feature_name:$ngx_feature" in
    yes::"C compiler" | \\
    yes:NGX_HAVE_GCC_ATOMIC:* | \\
    yes:NGX_HAVE_C99_VARIADIC_MACROS:* | \\
    yes:NGX_HAVE_GCC_VARIADIC_MACROS:* | \\
    yes:NGX_HAVE_MAP_ANON:* | \\
    yes:NGX_HAVE_EPOLL:*)
        echo "[cross: compile/link only; UOS runtime required]" >> $NGX_AUTOCONF_ERR
        ngx_feature_run=no
    ;;
    yes:* | value:* | bug:*)
        echo " disabled in cross smoke build (runtime probe deferred)"
        return
    ;;
esac
''')
replace('auto/types/sizeof',
    '    printf("%d", (int) sizeof($ngx_type));',
    '    _Static_assert(sizeof($ngx_type) == $ngx_candidate_size, "size probe");')
replace('auto/types/sizeof','ngx_size=\n',
    'ngx_size=\nfor ngx_candidate_size in 4 8; do\n')
replace('auto/types/sizeof',
    '    ngx_size=\x60$NGX_AUTOTEST\x60\n    echo " $ngx_size bytes"\nfi',
    '    ngx_size=$ngx_candidate_size\n    echo " $ngx_size bytes (target compile-time assertion)"\n    break\nfi\ndone')
(root/'auto/endianness').write_text('''echo "checking target byte order by compile-time assertion"
cat > $NGX_AUTOTEST.c <<'END'
#if !defined(__BYTE_ORDER__) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error SW64 smoke requires little endian
#endif
int main(void) { return 0; }
END
ngx_test="$CC $CC_TEST_FLAGS $CC_AUX_FLAGS -o $NGX_AUTOTEST $NGX_AUTOTEST.c $NGX_LD_OPT"
if eval "$ngx_test >> $NGX_AUTOCONF_ERR 2>&1"; then
    have=NGX_HAVE_LITTLE_ENDIAN . auto/have
else
    echo "Target byte-order assertion failed"; exit 1
fi
rm -f $NGX_AUTOTEST*
''')
replace('auto/os/linux','uname -r',"printf '4.19.90'")
# UOS SW64 defines st_blocks as unsigned while st_size/off_t is signed.
# Normalize allocated byte counts to the off_t used by Nginx; keep -Werror.
p=root/'src/os/unix/ngx_files.h'
s=p.read_text()
for old,new,count in [
    ('(sb)->st_blocks * 512','((off_t) (sb)->st_blocks * 512)',3),
    ('(dir)->info.st_blocks * 512','((off_t) (dir)->info.st_blocks * 512)',1),
]:
    if s.count(old)!=count: raise RuntimeError('Unexpected st_blocks expressions')
    s=s.replace(old,new)
p.write_text(s)
print('Applied explicit Nginx cross-configuration adaptations')

