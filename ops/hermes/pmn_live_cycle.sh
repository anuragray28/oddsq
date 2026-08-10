#!/usr/bin/env bash
set -euo pipefail

cd /home/ubuntu/pmn

export PYTHONUNBUFFERED=1
# Default to zero-token mode. Set PMN_HERMES_ENABLED=1 only for an explicit
# manual editorial run; the production website should keep publishing Python
# static data even when model/provider tokens are unavailable.
export PMN_HERMES_ENABLED="${PMN_HERMES_ENABLED:-0}"
export PMN_HERMES_COMMAND="${PMN_HERMES_COMMAND:-/home/ubuntu/.local/bin/hermes}"
export PMN_HERMES_PROVIDER="${PMN_HERMES_PROVIDER:-openai-codex}"
export PMN_HERMES_MODEL="${PMN_HERMES_MODEL:-gpt-5.5}"
export PMN_HERMES_TIMEOUT_SECONDS="${PMN_HERMES_TIMEOUT_SECONDS:-120}"
export PMN_HERMES_MAX_TURNS="${PMN_HERMES_MAX_TURNS:-2}"
export PMN_RESEARCH_FETCH="${PMN_RESEARCH_FETCH:-1}"
export PMN_RESEARCH_PROVIDER="${PMN_RESEARCH_PROVIDER:-google}"
export PMN_RESEARCH_MAX_FETCHES="${PMN_RESEARCH_MAX_FETCHES:-24}"

python3 -m pmn.orchestrator.cli run-forever --interval 900
