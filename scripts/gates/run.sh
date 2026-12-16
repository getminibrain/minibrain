#!/usr/bin/env bash
set -u

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
all=(smoke installer docker compose helm two-machines sso hsm security)

usage() {
    printf 'usage: scripts/gates/run.sh [gate ...]\ngates: %s\n' "${all[*]}"
}

if [ "${1:-}" = -h ] || [ "${1:-}" = --help ]; then
    usage
    exit 0
fi

if [ "$#" -gt 0 ]; then
    gates=("$@")
else
    gates=("${all[@]}")
fi

for gate in "${gates[@]}"; do
    if [ ! -f "$here/$gate.sh" ]; then
        usage >&2
        printf 'unknown gate: %s\n' "$gate" >&2
        exit 2
    fi
done

GATES_RUN_ID=$(date +%s)-$$
export GATES_RUN_ID

failed=0
for gate in "${gates[@]}"; do
    if ! bash "$here/$gate.sh"; then
        failed=$((failed + 1))
    fi
done

rm -f "${GATES_STATE:-$here/../../.gates}/stamps/$GATES_RUN_ID".*
if [ "$failed" -gt 0 ]; then
    printf '%s of %s gates failed\n' "$failed" "${#gates[@]}"
    exit 1
fi
