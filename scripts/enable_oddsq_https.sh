#!/usr/bin/env bash
set -euo pipefail

DOMAIN="oddsq.com"
WWW="www.oddsq.com"
EXPECTED_IP="3.6.87.128"

resolve_ips() {
  getent ahostsv4 "$1" | awk '{print $1}' | sort -u | tr '\n' ' '
}

for HOST in "$DOMAIN" "$WWW"; do
  IPS="$(resolve_ips "$HOST")"
  echo "$HOST -> ${IPS:-NO_A_RECORD}"
  if ! echo " $IPS " | grep -q " $EXPECTED_IP "; then
    echo "DNS is not ready for $HOST. Expected $EXPECTED_IP."
    exit 1
  fi
done

sudo certbot --nginx -d "$DOMAIN" -d "$WWW" --redirect --agree-tos --register-unsafely-without-email
sudo nginx -t
sudo systemctl reload nginx

echo "HTTPS enabled for https://$DOMAIN"
