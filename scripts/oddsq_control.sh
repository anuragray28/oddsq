#!/usr/bin/env bash
set -euo pipefail

# Safe production switch: pauses/resumes background work without taking the
# public website offline or deleting any state.
TIMERS=(
  pmn-cycle.timer
  pmn-heisenberg-ingest.timer
  pmn-heartbeat.timer
)

usage() {
  echo "Usage: $0 {on|off|status}"
}

require_sudo() {
  if [[ ${EUID} -ne 0 ]]; then
    exec sudo -- "$0" "$@"
  fi
}

show_status() {
  local enabled active next
  printf '%-32s %-10s %-10s %s\n' "UNIT" "ENABLED" "ACTIVE" "NEXT"
  for unit in "${TIMERS[@]}"; do
    enabled="$(systemctl is-enabled "${unit}" 2>/dev/null || true)"
    active="$(systemctl is-active "${unit}" 2>/dev/null || true)"
    next="$(systemctl show "${unit}" -p NextElapseUSecRealtime --value 2>/dev/null || true)"
    printf '%-32s %-10s %-10s %s\n' "${unit}" "${enabled:-unknown}" "${active:-unknown}" "${next:--}"
  done
  printf '%-32s %-10s\n' "pmn-cycle.service" "$(systemctl is-active pmn-cycle.service 2>/dev/null || true)"
}

command="${1:-status}"
case "${command}" in
  on)
    require_sudo "$@"
    systemctl enable --now "${TIMERS[@]}"
    systemctl reset-failed pmn-cycle.service pmn-heisenberg-ingest.service pmn-heartbeat.service
    echo "OddsQ background processing is ON. The public website remained online."
    show_status
    ;;
  off)
    require_sudo "$@"
    systemctl disable --now "${TIMERS[@]}"
    if systemctl is-active --quiet pmn-cycle.service; then
      systemctl stop pmn-cycle.service
    fi
    if systemctl is-active --quiet pmn-heisenberg-ingest.service; then
      systemctl stop pmn-heisenberg-ingest.service
    fi
    echo "OddsQ background processing is OFF. The public website remains online with its last verified edition."
    show_status
    ;;
  status)
    show_status
    ;;
  *)
    usage >&2
    exit 64
    ;;
esac
