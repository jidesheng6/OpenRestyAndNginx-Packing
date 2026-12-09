#!/usr/bin/env bash
# Only starts and stops our own foreground child. No system services.
set -euo pipefail
BASE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
BIN="$BASE/sbin/nginx"
PORT=${1:-18080}
[[ "$PORT" =~ ^[0-9]{4,5}$ ]] && (( PORT >= 1024 && PORT <= 65535 )) || {
    echo 'Port must be between 1024 and 65535' >&2; exit 2;
}
test -x "$BIN"
command -v curl >/dev/null || { echo 'curl is required for the HTTP check' >&2; exit 2; }
RUNTIME=$(mktemp -d /tmp/sw64-nginx-check.XXXXXX)
pid=
cleanup() {
    if [[ -n "$pid" ]] && [[ -r "/proc/$pid/status" ]]; then
        parent=$(awk '/^PPid:/ {print $2}' "/proc/$pid/status")
        exe=$(readlink "/proc/$pid/exe" || true)
        if [[ "$parent" = "$$" && "$exe" = "$BIN" ]]; then
            kill -QUIT "$pid" 2>/dev/null || true
        fi
        wait "$pid" 2>/dev/null || true
    fi
    echo "Test logs retained at $RUNTIME"
}
trap cleanup EXIT
mkdir -p "$RUNTIME/logs" "$RUNTIME/html"
printf 'sw64 nginx smoke ok\n' > "$RUNTIME/html/index.html"
cat > "$RUNTIME/nginx.conf" <<EOF
daemon off;
master_process off;
pid $RUNTIME/logs/nginx.pid;
error_log $RUNTIME/logs/error.log notice;
events { use epoll; worker_connections 64; }
http {
    access_log $RUNTIME/logs/access.log;
    default_type text/plain;
    client_body_temp_path $RUNTIME/client_temp;
    proxy_temp_path $RUNTIME/proxy_temp;
    fastcgi_temp_path $RUNTIME/fastcgi_temp;
    uwsgi_temp_path $RUNTIME/uwsgi_temp;
    scgi_temp_path $RUNTIME/scgi_temp;
    server {
        listen 127.0.0.1:$PORT;
        server_name localhost;
        root $RUNTIME/html;
        location / { index index.html; }
    }
}
EOF
"$BIN" -V 2>&1 | tee "$RUNTIME/nginx-V.txt"
"$BIN" -p "$RUNTIME/" -c "$RUNTIME/nginx.conf" -t
"$BIN" -p "$RUNTIME/" -c "$RUNTIME/nginx.conf" >"$RUNTIME/stdout.log" 2>&1 &
pid=$!
ok=0
for attempt in {1..20}; do
    if ! kill -0 "$pid" 2>/dev/null; then
        cat "$RUNTIME/stdout.log" "$RUNTIME/logs/error.log" >&2
        echo 'Test Nginx could not start (check port conflict)' >&2; exit 1
    fi
    response=$(curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 "http://127.0.0.1:$PORT/" 2>/dev/null || true)
    if [[ "$response" = 'sw64 nginx smoke ok' ]]; then ok=1; break; fi
    sleep 0.2
done
test "$ok" = 1 || { echo 'HTTP check failed' >&2; exit 1; }
for attempt in {1..10}; do
    test "$(curl --noproxy '*' -fsS --max-time 2 "http://127.0.0.1:$PORT/")" = 'sw64 nginx smoke ok'
done
cleanup
pid=
trap - EXIT
echo 'PASS: isolated Nginx -V, -t, epoll, HTTP requests and graceful shutdown'

