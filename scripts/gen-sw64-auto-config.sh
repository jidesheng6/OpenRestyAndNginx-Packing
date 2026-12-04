#!/usr/bin/env bash
# 为 SW64 交叉编译预生成 ngx_auto_config.h。
#
# nginx 的 ./configure 会编译并运行探测程序来判断系统特性；交叉编译时无法
# 在 x86 主机上运行 sw64 二进制，因此需要先在本机架构用“完全相同的 nginx
# 版本和完全相同的 configure 参数”跑一次 configure，把生成的
# objs/ngx_auto_config.h 保存下来，供 build-nginx.sh 的 sw64 分支使用。
#
# 用法（在 AlmaLinux 8 容器内，有 nginx 源码时）：
#   NGINX_VERSION=1.31.10 \
#   OUT=/work/.cache/sw64/ngx_auto_config.h \
#   bash scripts/gen-sw64-auto-config.sh
#
# 注意：本脚本生成的头文件反映本机（x86_64）的特性探测结果。SW64 与 x86_64
# 同属 64 位、小端、POSIX，绝大多数特性一致；但如个别特性不同，需手工核对
# 生成的宏定义。这是 nginx 交叉编译的通用折中方案。
set -euo pipefail

: "${NGINX_VERSION:?NGINX_VERSION is required}"
OUT="${OUT:-$PWD/.cache/sw64/ngx_auto_config-$NGINX_VERSION.h}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WORKSPACE="${WORKSPACE_DIR:-$REPO_ROOT}"
CACHE_DIR="$WORKSPACE/.cache"
BUILD_ROOT="${BUILD_ROOT:-$WORKSPACE/.build/gen-auto-config}"
SRC_DIR="$BUILD_ROOT/nginx-$NGINX_VERSION"

mkdir -p "$CACHE_DIR" "$(dirname "$OUT")"

# 复用 build-nginx.sh 的下载缓存（若已有则直接用）。
SRC_TAR="$CACHE_DIR/nginx-$NGINX_VERSION.tar.gz"
if [ ! -s "$SRC_TAR" ]; then
  echo "downloading nginx-$NGINX_VERSION.tar.gz"
  curl -fL --retry 5 --retry-delay 3 --connect-timeout 30 \
    -o "$SRC_TAR" "https://nginx.org/download/nginx-$NGINX_VERSION.tar.gz"
fi

rm -rf "$SRC_DIR"
mkdir -p "$SRC_DIR"
tar -xzf "$SRC_TAR" -C "$BUILD_ROOT"
cd "$SRC_DIR"

echo "==> Probing with native configure (same flags as build-nginx.sh, EXTRA_MODULES=0)"
./configure \
  --prefix=/usr/local/nginx \
  --sbin-path=/usr/local/nginx/sbin/nginx \
  --conf-path=/usr/local/nginx/conf/nginx.conf \
  --error-log-path=logs/error.log \
  --http-log-path=logs/access.log \
  --pid-path=logs/nginx.pid \
  --lock-path=logs/nginx.lock \
  --modules-path=/usr/local/nginx/modules \
  --user=root \
  --group=root \
  --with-compat \
  --with-file-aio \
  --with-threads \
  --with-pcre-jit \
  --with-http_ssl_module \
  --with-http_v2_module \
  --with-http_v3_module \
  --with-http_realip_module \
  --with-http_addition_module \
  --with-http_sub_module \
  --with-http_dav_module \
  --with-http_flv_module \
  --with-http_mp4_module \
  --with-http_gunzip_module \
  --with-http_gzip_static_module \
  --with-http_auth_request_module \
  --with-http_random_index_module \
  --with-http_secure_link_module \
  --with-http_degradation_module \
  --with-http_slice_module \
  --with-http_stub_status_module \
  --with-mail \
  --with-mail_ssl_module \
  --with-stream \
  --with-stream_ssl_module \
  --with-stream_ssl_preread_module \
  --with-stream_realip_module

cp -f "$SRC_DIR/objs/ngx_auto_config.h" "$OUT"
echo "==> Generated: $OUT"
echo "下一步：把该文件作为 SW64_NGX_AUTO_CONFIG 传给 build-nginx.sh。"
