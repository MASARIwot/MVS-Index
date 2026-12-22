#!/bin/sh
set -eu

if [ -z "${ADMIN_GATEWAY_TOKEN:-}" ]; then
  echo "ADMIN_GATEWAY_TOKEN is required" >&2
  exit 1
fi

envsubst '${ADMIN_GATEWAY_TOKEN}' \
  < /etc/nginx/nginx.conf.template \
  > /tmp/nginx.conf

exec nginx -c /tmp/nginx.conf -g 'daemon off;'
