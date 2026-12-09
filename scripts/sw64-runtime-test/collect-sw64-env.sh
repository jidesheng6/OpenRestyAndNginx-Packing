#!/usr/bin/env bash
# Read-only environment inventory. Does not install or configure anything.
set -u
printf '%s\n' '=== OS ==='
for file in /etc/os-release /etc/uos-release /etc/kylin-release; do
    if [ -r "$file" ]; then printf '%s\n' "$file"; cat "$file"; fi
done
printf '%s\n' '=== KERNEL / CPU ==='
uname -a
if [ -r /proc/cpuinfo ]; then sed -n '1,65p' /proc/cpuinfo; fi
printf '%s\n' '=== LIBC ==='
getconf GNU_LIBC_VERSION 2>/dev/null || true
printf '%s\n' '=== LOADER AND LIBRARIES ==='
for path in /lib/ld-linux.so.2 /lib/ld-linux-sw-64.so.2 /lib64/ld-linux-sw-64.so.2 \
            /lib/libc.so.6 /lib/libc.so.6.1 /lib64/libc.so.6 /lib64/libc.so.6.1; do
    if [ -e "$path" ]; then ls -l "$path"; fi
done
if command -v readelf >/dev/null 2>&1; then
    printf '%s\n' '=== NATIVE SHELL ELF ==='
    readelf -h -l -d /bin/sh 2>/dev/null || true
fi
printf '%s\n' '=== PACKAGE ARCH / LIBC VERSION ==='
if command -v rpm >/dev/null 2>&1; then rpm -q glibc libgcc libxcrypt; fi
if command -v dpkg-query >/dev/null 2>&1; then
    dpkg-query -W -f='${binary:Package} ${Version} ${Architecture}\n' libc6 libgcc1 libgcc-s1 2>/dev/null || true
fi
printf '%s\n' 'Read-only inventory complete; no application/service changes.'

