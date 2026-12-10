#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start helm
need docker kind kubectl helm curl jq python3

ensure_image

cluster=mbgate-helm
namespace=minibrain
export KUBECONFIG=$GATE_WORK/kubeconfig
chart=$GATES_ROOT/deploy/helm/minibrain
coordinator_port=$(free_port)
gateway_port=$(free_port)
coordinator=http://127.0.0.1:$coordinator_port
gateway=http://127.0.0.1:$gateway_port

kctl() {
    kubectl --namespace "$namespace" "$@"
}

forward() {
    local target=$1 local_port=$2 remote_port=$3
    kctl port-forward "$target" "$local_port:$remote_port" >>"$GATE_WORK/forward.log" 2>&1 &
    cleanup "kill $!"
}

pods_ready() {
    local selector=$1 want=$2 ready
    ready=$(kctl get pods -l "$selector" -o json |
        jq '[.items[] | select(any(.status.conditions[]?; .type == "Ready" and .status == "True"))] | length')
    [ "$ready" -ge "$want" ]
}

cleanup "kind delete cluster --name $cluster"
cleanup "kind export logs '$GATES_LOG_DIR/helm-cluster' --name $cluster"
kind delete cluster --name "$cluster" || true
kind create cluster --name "$cluster" --wait 180s
kind load docker-image "$GATES_IMAGE" --name "$cluster"

image_repository=${GATES_IMAGE%%:*}
image_tag=${GATES_IMAGE##*:}

helm lint "$chart"
helm install minibrain "$chart" --namespace "$namespace" --create-namespace \
    --set image.registry= --set "image.repository=$image_repository" --set "image.tag=$image_tag" \
    --set image.variant=cpu \
    --set coordinator.persistence.size=2Gi \
    --set 'pools[0].name=gpu' --set 'pools[0].gpus=0' --set 'pools[0].shmSize=1Gi' \
    --set 'pools[0].persistence.size=2Gi'

kctl rollout status statefulset/minibrain-coordinator --timeout=600s
kctl rollout status deployment/minibrain-gateway --timeout=300s
pods_ready app.kubernetes.io/component=coordinator 1 || fail "the coordinator pod is not Ready"
pods_ready app.kubernetes.io/component=gateway 2 || fail "fewer than two gateway pods are Ready"
say "coordinator and two gateways are Ready"

forward service/minibrain-coordinator "$coordinator_port" 8000
forward service/minibrain-gateway "$gateway_port" 8100
wait_for 60 "the coordinator through port-forward" has_status 200 "$coordinator/readyz"
wait_for 60 "a gateway through port-forward" has_status 200 "$gateway/readyz"

link=$(kctl exec minibrain-coordinator-0 -- minibrain admin setup-link --url "$coordinator")
token=$(printf '%s' "$link" | setup_token_from)
[ -n "$token" ] || fail "minibrain admin setup-link printed no link: $link"
create_admin "$coordinator" "$token"
[ "$(session_role "$coordinator")" = admin ] || fail "the setup link did not make an Admin"

approve_machine "$coordinator" gpu
wait_for 240 "the worker pod to be online in the pool gpu" worker_online "$coordinator" gpu
kctl get pod minibrain-worker-gpu-0 -o json | jq -e '.status.phase == "Running"' || fail "minibrain-worker-gpu-0 is not Running"

key=$(api "$coordinator" POST /api/keys -d '{"name":"helm gate","all_models":true,"expires_in_days":1}' | jq -r .secret)
if [ -z "$key" ] || [ "$key" = null ]; then fail "could not make an API key"; fi
wait_for 120 "the gateways to answer /v1/models with the key" has_status 200 -H "Authorization: Bearer $key" "$gateway/v1/models"
expect_status 401 "$gateway/v1/models"

kctl delete pod minibrain-coordinator-0 --wait=true
kctl rollout status statefulset/minibrain-coordinator --timeout=600s
wait_for 60 "the gateway to keep answering /v1 while the coordinator restarted" \
    has_status 200 -H "Authorization: Bearer $key" "$gateway/v1/models"
