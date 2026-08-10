#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/pmn
exec python3 -m http.server 80 --bind 0.0.0.0
