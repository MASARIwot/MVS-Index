#!/bin/sh
set -eu

if [ -z "${ADMIN_GATEWAY_TOKEN:-}" ]; then
  echo "ADMIN_GATEWAY_TOKEN is required" >&2
  exit 1
fi

CERT_DIR=/etc/letsencrypt/live/melvoice.com

cert_sum() {
  cat "$CERT_DIR/fullchain.pem" "$CERT_DIR/privkey.pem" 2>/dev/null | md5sum
}

# Without a certificate nginx serves plain HTTP only.
render() {
  MVS_TLS_LISTEN=""
  MVS_HTTPS_REDIRECT=""
  if [ -r "$CERT_DIR/fullchain.pem" ] && [ -r "$CERT_DIR/privkey.pem" ]; then
    MVS_TLS_LISTEN="listen 8443 ssl; ssl_certificate $CERT_DIR/fullchain.pem; ssl_certificate_key $CERT_DIR/privkey.pem;"
    MVS_HTTPS_REDIRECT='"~^http:(www\.)?melvoice\.com:" 1;'
  fi
  export MVS_TLS_LISTEN MVS_HTTPS_REDIRECT
  envsubst '${ADMIN_GATEWAY_TOKEN} ${MVS_TLS_LISTEN} ${MVS_HTTPS_REDIRECT}' \
    < /etc/nginx/nginx.conf.template \
    > /tmp/nginx.conf
}

loaded=$(cert_sum)
render

# Pick up newly issued and renewed certificates.
(
  while sleep "${MVS_CERT_CHECK_SECONDS:-60}"; do
    current=$(cert_sum)
    if [ "$current" != "$loaded" ]; then
      render
      nginx -c /tmp/nginx.conf -s reload && loaded=$current
    fi
  done
) &

exec nginx -c /tmp/nginx.conf -g 'daemon off;'
