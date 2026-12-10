#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start two-machines
need docker curl uv python3

ensure_image
hf=$(hf_cache_dir)
network=mbgate-two-machines
coordinator=mbgate-coordinator
worker=mbgate-worker
port=$(free_port)

cleanup "docker network rm $network"
cleanup "docker volume rm -f $coordinator-data $worker-data"
cleanup "docker rm -f $coordinator $worker"
docker rm -f "$coordinator" "$worker" || true
docker volume rm -f "$coordinator-data" "$worker-data"
docker network rm "$network" || true
docker network create "$network"

docker run -d --name "$coordinator" --network "$network" -p "127.0.0.1:$port:8000" \
    -v "$coordinator-data:/data" -v "$hf:/cache/hf" \
    -e MINIBRAIN_TELEMETRY=0 -e HF_HOME=/cache/hf \
    "$GATES_IMAGE" serve --host 0.0.0.0 --port 8000
wait_for 240 "the coordinator to report healthy" container_is_healthy "$coordinator"

docker run -d --name "$worker" --hostname "$worker" --network "$network" --no-healthcheck \
    -v "$worker-data:/data" -v "$hf:/cache/hf" \
    -e MINIBRAIN_TELEMETRY=0 -e HF_HOME=/cache/hf \
    "$GATES_IMAGE" worker --coordinator "http://$coordinator:8000" --pool gpu --advertise "$worker" --engine-bind 0.0.0.0
wait_for 120 "the worker to ask for approval" sh -c "docker logs $worker 2>&1 | grep 'Code ' >/dev/null"
docker logs "$worker" 2>&1 | grep 'Code ' | head -n 1

token=$(docker logs "$coordinator" 2>&1 | setup_token_from)
[ -n "$token" ] || fail "no setup link in the coordinator log"
gate_python "$GATES_DIR/two_machines_check.py" "http://127.0.0.1:$port" "$token" "$worker" | tee "$GATE_WORK/check.out"

engine_url=$(sed -n 's/^ENGINE_URL=//p' "$GATE_WORK/check.out")
[ -n "$engine_url" ] || fail "the check did not report the engine's address"
docker logs "$worker" >"$GATE_WORK/worker.log" 2>&1
grep -q "Approved: this machine joins pool gpu" "$GATE_WORK/worker.log" || fail "the worker did not print the approval"
grep -q "engine TLS on" "$GATE_WORK/worker.log" || fail "the worker did not report engine TLS on"
docker exec "$coordinator" python -I -c '
import socket, ssl, sys
from urllib.parse import urlparse
url = urlparse(sys.argv[1])
context = ssl.create_default_context()
try:
    with socket.create_connection((url.hostname, url.port), timeout=10) as raw:
        context.wrap_socket(raw, server_hostname=url.hostname)
except ssl.SSLCertVerificationError:
    print("the engine presents a certificate that the system CAs do not trust")
    raise SystemExit(0)
raise SystemExit("the engine is reachable without its own CA")
' "$engine_url"
docker exec "$coordinator" python -I -c '
import sys, urllib.request
from urllib.parse import urlparse
url = urlparse(sys.argv[1])
try:
    urllib.request.urlopen(f"http://{url.hostname}:{url.port}/", timeout=10)
except Exception as error:
    print(f"plain HTTP to the engine fails: {error}")
    raise SystemExit(0)
raise SystemExit("the engine answered plain HTTP")
' "$engine_url"
