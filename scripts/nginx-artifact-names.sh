#!/usr/bin/env bash
# File names identify the selected product line; package identity remains nginx.
: "${NGINX_CHANNEL:?NGINX_CHANNEL must be mainline or stable}"
case "$NGINX_CHANNEL" in
  mainline|stable) NGINX_ARTIFACT_PREFIX="nginx-$NGINX_CHANNEL" ;;
  *) echo 'error: NGINX_CHANNEL must be mainline or stable' >&2; exit 2 ;;
esac
