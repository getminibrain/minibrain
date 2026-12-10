#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start compose
need docker curl jq python3 openssl

ensure_image
hf=$(hf_cache_dir)

compose_up() {
    local project=$1 folder=$2
    cleanup "cd '$folder' && docker compose -p $project down -v --remove-orphans"
    (cd "$folder" && docker compose -p "$project" up -d)
}

compose_cmd() {
    local project=$1 folder=$2
    shift 2
    (cd "$folder" && docker compose -p "$project" "$@")
}

service_is_healthy() {
    local project=$1 folder=$2 service=$3 id
    id=$(compose_cmd "$project" "$folder" ps -q "$service")
    [ -n "$id" ] && container_is_healthy "$id"
}

single_container() {
    local folder=$GATE_WORK/single project=mbgate-compose-single port base token
    port=$(free_port)
    base=http://127.0.0.1:$port
    mkdir -p "$folder"
    cp "$GATES_ROOT/compose.yaml" "$folder/compose.yaml"
    printf 'MINIBRAIN_IMAGE=%s\n' "$GATES_IMAGE" >"$folder/.env"
    cat >"$folder/compose.override.yaml" <<YAML
services:
  minibrain:
    build: !reset null
    pull_policy: never
    deploy: !reset null
    ports: !override
      - "127.0.0.1:$port:8000"
    volumes:
      - $hf:/cache/hf
    environment:
      HF_HOME: /cache/hf
      MINIBRAIN_TELEMETRY: "0"
YAML

    compose_up "$project" "$folder"
    wait_for 240 "the single container to report healthy" service_is_healthy "$project" "$folder" minibrain
    expect_status 200 "$base/readyz"
    expect_status 401 "$base/v1/models"
    token=$(compose_cmd "$project" "$folder" logs minibrain 2>&1 | setup_token_from)
    [ -n "$token" ] || fail "no setup link in the compose log"
    create_admin "$base" "$token"
    [ "$(session_role "$base")" = admin ] || fail "the setup link did not make an Admin"
    expect_status 200 -b "$GATE_WORK/jar" "$base/api/models"

    compose_cmd "$project" "$folder" restart minibrain
    wait_for 240 "the single container to be healthy after a restart" service_is_healthy "$project" "$folder" minibrain
    curl -sS -H 'content-type: application/json' \
        -d "{\"email\":\"$GATES_ADMIN_EMAIL\",\"password\":\"$GATES_ADMIN_PASSWORD\"}" "$base/api/auth/login" |
        jq -e .csrf_token >/dev/null || fail "the admin cannot sign in after a restart: the volume lost its data"
    compose_cmd "$project" "$folder" down -v --remove-orphans
}

split_layout() {
    local folder=$GATE_WORK/split project=mbgate-compose-split coordinator gateway base token password key
    coordinator=$(free_port)
    gateway=$(free_port)
    base=http://127.0.0.1:$coordinator
    password=$(openssl rand -hex 16)
    mkdir -p "$folder"
    cp "$GATES_ROOT/deploy/compose/compose.yaml" "$folder/compose.yaml"
    cp "$GATES_ROOT/deploy/compose/.env.example" "$folder/.env"
    set_env_value "$folder/.env" MINIBRAIN_IMAGE "$GATES_IMAGE"
    set_env_value "$folder/.env" MINIBRAIN_GATEWAY_TOKEN "$(openssl rand -hex 32)"
    set_env_value "$folder/.env" COMPOSE_PROFILES postgres
    set_env_value "$folder/.env" POSTGRES_PASSWORD "$password"
    set_env_value "$folder/.env" MINIBRAIN_DATABASE_URL "postgresql+psycopg://minibrain:\${POSTGRES_PASSWORD}@postgres:5432/minibrain"
    cat >"$folder/compose.override.yaml" <<YAML
services:
  coordinator:
    pull_policy: never
    ports: !override
      - "127.0.0.1:$coordinator:8000"
    volumes:
      - $hf:/cache/hf
    environment:
      HF_HOME: /cache/hf
      MINIBRAIN_TELEMETRY: "0"
  gateway:
    pull_policy: never
    ports: !override
      - "127.0.0.1:$gateway:8100"
    environment:
      MINIBRAIN_TELEMETRY: "0"
  worker:
    pull_policy: never
    deploy: !reset null
    volumes:
      - $hf:/cache/hf
    environment:
      HF_HOME: /cache/hf
      MINIBRAIN_TELEMETRY: "0"
YAML

    compose_up "$project" "$folder"
    wait_for 300 "postgres to report healthy" service_is_healthy "$project" "$folder" postgres
    wait_for 300 "the coordinator to report healthy" service_is_healthy "$project" "$folder" coordinator
    wait_for 300 "the gateway to report healthy" service_is_healthy "$project" "$folder" gateway
    expect_status 200 "$base/readyz"
    expect_status 200 "http://127.0.0.1:$gateway/readyz"

    tables=$(compose_cmd "$project" "$folder" exec -T postgres psql -U minibrain -d minibrain -tA \
        -c "select count(*) from information_schema.tables where table_schema = 'public'")
    [ "$tables" -gt 10 ] || fail "the coordinator wrote $tables tables to Postgres, expected its schema"
    say "Postgres holds $tables tables"

    token=$(compose_cmd "$project" "$folder" logs coordinator 2>&1 | setup_token_from)
    [ -n "$token" ] || fail "no setup link in the coordinator log"
    create_admin "$base" "$token"
    [ "$(session_role "$base")" = admin ] || fail "the setup link did not make an Admin"

    approve_machine "$base" gpu
    wait_for 240 "gpu-01 to be online in the pool gpu" worker_online "$base" gpu
    host=$(api "$base" GET /api/compute/pools | jq -r '.[] | select(.name == "gpu") | .nodes[0].host')
    [ "$host" = gpu-01 ] || fail "the worker in the pool gpu is '$host', expected gpu-01"

    key=$(api "$base" POST /api/keys -d '{"name":"compose gate","all_models":true,"expires_in_days":1}' | jq -r .secret)
    if [ -z "$key" ] || [ "$key" = null ]; then fail "could not make an API key"; fi
    wait_for 120 "the gateway to accept the new key" has_status 200 -H "Authorization: Bearer $key" "http://127.0.0.1:$gateway/v1/models"
    expect_status 401 "http://127.0.0.1:$gateway/v1/models"

    compose_cmd "$project" "$folder" restart coordinator
    wait_for 300 "the coordinator to be healthy after a restart" service_is_healthy "$project" "$folder" coordinator
    wait_for 120 "the gateway to keep answering /v1 after the coordinator restarted" \
        has_status 200 -H "Authorization: Bearer $key" "http://127.0.0.1:$gateway/v1/models"
    wait_for 180 "gpu-01 to be online again" worker_online_after_login "$base" gpu
    compose_cmd "$project" "$folder" down -v --remove-orphans
}

worker_online_after_login() {
    login_admin "$1" && worker_online "$1" "$2"
}

single_container
split_layout
