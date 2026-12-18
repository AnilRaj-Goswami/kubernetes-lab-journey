#!/usr/bin/env bash
# Called after the workflow's timed preflight. Each playbook keeps its own serial order.
set -euo pipefail
cd "$(dirname "$0")"
target=${PROVISION_UNTIL:-prerequisites}
case "$target" in
  prerequisites|containerd|kubernetes|control-plane|workers|network|full) ;;
  *) echo "::error::Unknown provisioning target"; exit 2 ;;
esac
if [[ ${RECOVER_CALICO:-false} == true ]]; then
  echo "::error::Calico recovery is unsupported on this Ubuntu lab"
  exit 2
fi
attempt="${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
work=$(mktemp -d "${RUNNER_TEMP:?}/klj-stages.XXXXXXXX")
trap 'rm -f "$work/decision.json"; rmdir "$work"' EXIT

run_stage() {
  local label=$1 minutes=$2 book=$3 rc=0
  shift 3
  echo "::group::$label (limit ${minutes}m)"
  timeout --kill-after=15s "${minutes}m" ansible-playbook "playbooks/$book.yml" \
    -e "klj_attempt=$attempt" "$@" || rc=$?
  echo "::endgroup::"
  if ((rc == 124 || rc == 137)); then
    echo "::error::$label exceeded its ${minutes}m budget or was killed. Inspect guest operations before retrying."
  elif ((rc)); then
    echo "::error::$label failed (exit $rc)"
  fi
  if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
    printf -- '- %s (limit %sm) exit %s\n' "$label" "$minutes" "$rc" >> "$GITHUB_STEP_SUMMARY"
  fi
  return "$rc"
}

stop_after() {
  if [[ $target == "$1" ]]; then
    echo "Requested checkpoint reached: $target"
    exit 0
  fi
}

if [[ ${REQUIRE_CLEAN:-false} == true ]]; then
  run_stage clean-start 3 baseline -e klj_require_clean=true
fi
stop_after prerequisites
run_stage prepare 8 prepare-nodes
run_stage containerd 10 install-containerd
stop_after containerd
run_stage kubernetes 10 install-kubernetes
stop_after kubernetes
# Recheck immediately before kubeadm, even if a clean-start check ran earlier.
run_stage baseline 3 baseline -e "klj_decision_path=$work/decision.json" \
  -e "klj_require_clean=${REQUIRE_CLEAN:-false}"
[[ -s "$work/decision.json" ]] || { echo "::error::Missing rollback decision"; exit 1; }
run_stage control-plane 12 init-control-plane -e "@$work/decision.json"
stop_after control-plane
run_stage workers 12 join-workers -e "@$work/decision.json"
stop_after workers
run_stage network 12 install-network
stop_after network
run_stage validation 15 validate-cluster
