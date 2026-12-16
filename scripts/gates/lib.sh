#!/usr/bin/env bash

GATES_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
GATES_DIR=$GATES_ROOT/scripts/gates
GATES_STATE=${GATES_STATE:-$GATES_ROOT/.gates}
GATES_LOG_DIR=${GATES_LOG_DIR:-$GATES_STATE/logs}
GATES_CACHE=${GATES_CACHE:-$GATES_STATE/cache}
GATES_WHEEL_DIR=${GATES_WHEEL_DIR:-$GATES_STATE/wheel}
GATES_IMAGE=${GATES_IMAGE:-minibrain-gate:cpu}
GATES_ADMIN_EMAIL=gate@example.com
GATES_ADMIN_PASSWORD="correct horse battery staple"
export GATES_ROOT GATES_DIR GATES_STATE GATES_LOG_DIR GATES_CACHE GATES_WHEEL_DIR GATES_IMAGE
export MINIBRAIN_TELEMETRY=0

GATE=""
GATE_LOG=""
GATE_WORK=""
GATE_STARTED=0
GATE_REASON=""
GATE_CLEANUPS=()
CSRF=""

say() {
    printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"
}

gate_reason() {
    if [ -z "$GATE_REASON" ]; then
        GATE_REASON=$1
    fi
}

fail() {
    gate_reason "$*"
    say "FAILED: $*"
    exit 1
}

gate_error() {
    local status=$1 line=$2 command=$3
    gate_reason "line $line: '$command' exited $status"
}

cleanup() {
    GATE_CLEANUPS+=("$*")
}

run_cleanups() {
    local index
    if [ -n "${GATES_KEEP:-}" ]; then
        say "GATES_KEEP is set: leaving containers and files in place ($GATE_WORK)"
        return 0
    fi
    set +e +E
    trap - ERR
    for ((index = ${#GATE_CLEANUPS[@]} - 1; index >= 0; index--)); do
        eval "${GATE_CLEANUPS[index]}" >/dev/null 2>&1
    done
    GATE_CLEANUPS=()
}

gate_exit() {
    local status=$?
    trap - EXIT INT TERM
    run_cleanups
    local seconds=$((SECONDS - GATE_STARTED))
    if [ -z "${GATES_KEEP:-}" ]; then
        rm -rf "$GATE_WORK"
    fi
    if [ "$status" -eq 0 ]; then
        printf 'PASS %s\n' "$GATE" >&3
        say "PASS $GATE in ${seconds}s"
    else
        local reason=${GATE_REASON:-exited $status}
        reason=${reason//$'\n'/ }
        printf 'FAIL %s: %s (log %s)\n' "$GATE" "$reason" "$GATE_LOG" >&3
        say "FAIL $GATE after ${seconds}s: $reason"
    fi
    exit "$status"
}

gate_start() {
    GATE=$1
    mkdir -p "$GATES_LOG_DIR" "$GATES_CACHE"
    GATE_LOG=$GATES_LOG_DIR/$GATE.log
    : >"$GATE_LOG"
    exec 3>&1
    exec >>"$GATE_LOG" 2>&1
    GATE_STARTED=$SECONDS
    GATE_WORK=$(mktemp -d "${TMPDIR:-/tmp}/mbgate-$GATE.XXXXXX")
    set -Eeuo pipefail
    trap 'gate_error $? $LINENO "$BASH_COMMAND"' ERR
    trap gate_exit EXIT
    trap 'gate_reason "stopped by a signal"; exit 143' INT TERM
    say "gate $GATE on $(uname -sm), log $GATE_LOG"
}

need() {
    local command
    for command in "$@"; do
        command -v "$command" >/dev/null 2>&1 || fail "$command is not installed"
    done
}

free_port() {
    python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

wait_for() {
    local seconds=$1 what=$2
    shift 2
    local deadline=$((SECONDS + seconds))
    while ! "$@" >/dev/null 2>&1; do
        if [ "$SECONDS" -ge "$deadline" ]; then
            fail "timed out after ${seconds}s waiting for $what"
        fi
        sleep 2
    done
    say "$what"
}

http_status() {
    curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$@" || true
}

expect_status() {
    local want=$1 got
    shift
    got=$(http_status "$@")
    [ "$got" = "$want" ] || fail "$* answered $got, expected $want"
    say "$* answered $got"
}

has_status() {
    local want=$1
    shift
    [ "$(http_status "$@")" = "$want" ]
}

setup_token_from() {
    grep -o '/setup#token=[A-Za-z0-9_-]*' | head -n 1 | sed 's/.*token=//'
}

create_admin() {
    local base=$1 token=$2 answer
    answer=$(curl -sS --max-time 30 -c "$GATE_WORK/jar" -H 'content-type: application/json' \
        -d "{\"token\":\"$token\",\"email\":\"$GATES_ADMIN_EMAIL\",\"password\":\"$GATES_ADMIN_PASSWORD\"}" \
        "$base/api/auth/setup")
    CSRF=$(printf '%s' "$answer" | jq -er .csrf_token) || fail "setup answered: ${answer:0:300}"
    say "admin created"
}

login_admin() {
    local answer
    answer=$(curl -sS --max-time 30 -c "$GATE_WORK/jar" -H 'content-type: application/json' \
        -d "{\"email\":\"$GATES_ADMIN_EMAIL\",\"password\":\"$GATES_ADMIN_PASSWORD\"}" "$1/api/auth/login")
    CSRF=$(printf '%s' "$answer" | jq -er .csrf_token) || return 1
}

api() {
    local base=$1 method=$2 path=$3
    shift 3
    curl -sS --max-time 120 -b "$GATE_WORK/jar" -H "x-csrf-token: $CSRF" -H 'content-type: application/json' \
        -X "$method" "$base$path" "$@"
}

gate_python() {
    uv run --no-project --quiet --with httpx python -I "$@"
}

stamp() {
    mkdir -p "$GATES_STATE/stamps"
    printf '%s/stamps/%s.%s' "$GATES_STATE" "${GATES_RUN_ID:-standalone-$$}" "$1"
}

ensure_wheel() {
    if [ -e "$(stamp wheel)" ] || [ -n "${GATES_WHEEL_PREBUILT:-}" ]; then
        return 0
    fi
    say "building the wheel into $GATES_WHEEL_DIR"
    rm -rf "$GATES_WHEEL_DIR"
    mkdir -p "$GATES_WHEEL_DIR"
    cd "$GATES_ROOT"
    if [ ! -d web/node_modules ]; then
        pnpm --dir web install --frozen-lockfile
    fi
    if [ ! -f THIRD_PARTY_NOTICES.md ]; then
        uv run --no-project python -m scripts.third_party_notices
    fi
    uv build --wheel --out-dir "$GATES_WHEEL_DIR"
    touch "$(stamp wheel)"
}

wheel_file() {
    find "$GATES_WHEEL_DIR" -name 'minibrain-*-py3-none-any.whl' | head -n 1
}

wheel_uri() {
    python3 -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve().as_uri())' "$(wheel_file)"
}

ensure_image() {
    if [ -e "$(stamp image)" ]; then
        return 0
    fi
    need docker
    ensure_wheel
    say "building the image $GATES_IMAGE"
    cd "$GATES_ROOT"
    local extra=()
    if [ -n "${GATES_BUILD_CACHE:-}" ]; then
        mkdir -p "$GATES_BUILD_CACHE"
        extra=(--cache-from "type=local,src=$GATES_BUILD_CACHE" --cache-to "type=local,dest=$GATES_BUILD_CACHE.new,mode=max")
    fi
    docker buildx build --load --build-context "wheel=$GATES_WHEEL_DIR" --build-arg VARIANT=cpu \
        --build-arg "COMMIT=$(git rev-parse HEAD)" ${extra[@]+"${extra[@]}"} -t "$GATES_IMAGE" .
    if [ -n "${GATES_BUILD_CACHE:-}" ] && [ -d "$GATES_BUILD_CACHE.new" ]; then
        rm -rf "$GATES_BUILD_CACHE"
        mv "$GATES_BUILD_CACHE.new" "$GATES_BUILD_CACHE"
    fi
    touch "$(stamp image)"
}

container_health() {
    docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1"
}

container_is_healthy() {
    [ "$(container_health "$1")" = healthy ]
}

container_is_running() {
    [ "$(docker inspect --format '{{.State.Status}}' "$1")" = running ]
}

install_wheel() {
    local venv=$1 spec=$2
    uv venv --quiet --python 3.12 "$venv"
    if [ "$(uname -s)" = Linux ]; then
        UV_TORCH_BACKEND=cpu uv pip install --quiet --python "$venv/bin/python" "$spec"
    else
        uv pip install --quiet --python "$venv/bin/python" "$spec"
    fi
}

set_env_value() {
    local file=$1 name=$2 value=$3
    NAME=$name VALUE=$value awk '
        index($0, ENVIRON["NAME"] "=") == 1 { print ENVIRON["NAME"] "=" ENVIRON["VALUE"]; next }
        { print }
    ' "$file" >"$file.new"
    cat "$file.new" >"$file"
    rm -f "$file.new"
}

join_request_waiting() {
    [ "$(api "$1" GET /api/compute/join-requests | jq 'length')" -gt 0 ]
}

approve_machine() {
    local base=$1 pool=$2 id
    wait_for 240 "a machine asks to join" join_request_waiting "$base"
    id=$(api "$base" GET /api/compute/join-requests | jq -r '.[0].id')
    say "approving request $id for pool $pool"
    api "$base" POST "/api/compute/join-requests/$id/approve" -d "{\"pool\":\"$pool\"}"
}

worker_online() {
    api "$1" GET /api/compute/pools |
        jq -e --arg pool "$2" '.[] | select(.name == $pool) | .nodes[] | select(.online and (.roles | index("worker")))'
}

hf_cache_dir() {
    mkdir -p "$GATES_CACHE/hf"
    chmod 777 "$GATES_CACHE/hf"
    printf '%s' "$GATES_CACHE/hf"
}

session_role() {
    curl -sS --max-time 20 -b "$GATE_WORK/jar" "$1/api/auth/session" | jq -r '[.. | objects | .role? | strings][0] // "none"'
}

sha256_file() {
    python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"
}
