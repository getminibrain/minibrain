#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start docker
need docker curl jq python3

ensure_image
port=$(free_port)
base=http://127.0.0.1:$port
name=mbgate-docker
volume=mbgate-docker-data
hf=$(hf_cache_dir)

cleanup "docker rm -f $name"
cleanup "docker volume rm -f $volume"
docker rm -f "$name" || true
docker volume rm -f "$volume"

docker run -d --name "$name" --stop-timeout 30 \
    -p "127.0.0.1:$port:8000" -v "$volume:/data" -v "$hf:/cache/hf" \
    -e MINIBRAIN_TELEMETRY=0 -e HF_HOME=/cache/hf \
    "$GATES_IMAGE"

wait_for 240 "the container to report healthy" container_is_healthy "$name"
expect_status 200 "$base/healthz"
expect_status 200 "$base/readyz"
expect_status 200 "$base/"
expect_status 401 "$base/v1/models"
expect_status 401 "$base/api/models"

token=$(docker logs "$name" 2>&1 | setup_token_from)
[ -n "$token" ] || fail "no setup link in docker logs"
create_admin "$base" "$token"
[ "$(session_role "$base")" = admin ] || fail "the setup link did not make an Admin"
expect_status 200 -b "$GATE_WORK/jar" "$base/api/models"

docker cp "$GATES_ROOT/scripts/release_smoke.py" "$name:/tmp/release_smoke.py"
docker exec -e HF_HOME=/cache/hf "$name" python -I /tmp/release_smoke.py --command minibrain --no-train --slow-stop 30

started=$SECONDS
docker stop "$name"
code=$(docker inspect --format '{{.State.ExitCode}}' "$name")
[ "$code" = 0 ] || fail "the container stopped with exit code $code"
[ $((SECONDS - started)) -lt 30 ] || fail "docker stop took $((SECONDS - started))s"

docker start "$name"
wait_for 240 "the restarted container to report healthy" container_is_healthy "$name"
expect_status 200 "$base/readyz"
curl -sS -H 'content-type: application/json' -d "{\"email\":\"$GATES_ADMIN_EMAIL\",\"password\":\"$GATES_ADMIN_PASSWORD\"}" \
    "$base/api/auth/login" | jq -e .csrf_token >/dev/null || fail "the admin cannot sign in after a restart: the volume lost its data"
