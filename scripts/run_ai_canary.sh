#!/usr/bin/env bash
# Execute one explicitly requested AI curation cycle without changing the timer.
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "Run with sudo: sudo ./scripts/run_ai_canary.sh" >&2
  exit 1
fi

set -a
. /etc/pmn/pmn.env
. /etc/pmn/mysql.env
set +a

# The normal PMN environment owns provider/model selection. This command only
# turns AI curation on for the explicitly requested canary; it must never
# silently pin an old provider after the editorial runtime has changed.
export PMN_HERMES_ENABLED="${PMN_HERMES_ENABLED:-1}"
export PMN_HERMES_PROVIDER="${PMN_HERMES_PROVIDER:-kimi-coding}"
export PMN_HERMES_MODEL="${PMN_HERMES_MODEL:-kimi-k2.7-code}"
# Social distribution is deliberately excluded from launch-readiness canaries.
export PMN_PUBLISH_SOCIAL=0
export PMN_SOCIAL_TELEGRAM_LIVE=0
export HOME=/home/ubuntu
cd /home/ubuntu/pmn

exec runuser -u ubuntu --preserve-environment -- \
  /usr/bin/python3 -m pmn.orchestrator.cli run-once
