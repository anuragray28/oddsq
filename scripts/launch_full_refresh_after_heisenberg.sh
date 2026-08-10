#!/usr/bin/env bash
set -euo pipefail
UNIT="pmn-full-refresh-after-heisenberg-$(date -u +%Y%m%d%H%M%S)"
echo "$UNIT" > /tmp/pmn_full_refresh_unit.txt
sudo systemd-run \
  --unit="$UNIT" \
  --collect \
  --property=WorkingDirectory=/home/ubuntu/pmn \
  --property=RuntimeMaxSec=6h \
  --property=TimeoutStopSec=5min \
  --property=KillSignal=SIGTERM \
  /home/ubuntu/pmn/scripts/run_full_refresh_after_heisenberg.sh
printf '%s\n' "$UNIT"
systemctl status "$UNIT" --no-pager -l || true
