#!/usr/bin/env bash
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
gate_start sso
need docker curl uv pnpm

KEYCLOAK_IMAGE=${GATES_KEYCLOAK_IMAGE:-quay.io/keycloak/keycloak:26.8.2}
name=mbgate-keycloak
keycloak_port=$(free_port)
minibrain_port=$(free_port)
issuer=http://127.0.0.1:$keycloak_port/realms/corp
base=http://127.0.0.1:$minibrain_port
people_password=$(python3 -c 'import secrets; print(secrets.token_hex(12))')
client_secret=$(python3 -c 'import secrets; print(secrets.token_hex(16))')

ensure_wheel
cleanup "pkill -f '$GATE_WORK/venv'"
cleanup "docker rm -f $name"
install_wheel "$GATE_WORK/venv" "minibrain @ file://$(wheel_file)"

mkdir -p "$GATE_WORK/import"
realm=$GATE_WORK/import/realm.json
sed -e "s|@PASSWORD@|$people_password|g" -e "s|@SECRET@|$client_secret|g" -e "s|@PORT@|$minibrain_port|g" \
    "$GATES_DIR/sso-realm.json" >"$realm"

docker rm -f "$name" || true
docker create --name "$name" -p "127.0.0.1:$keycloak_port:8080" \
    -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e "KC_BOOTSTRAP_ADMIN_PASSWORD=$people_password" \
    -e "KC_HOSTNAME=http://127.0.0.1:$keycloak_port" -e KC_HTTP_ENABLED=true \
    "$KEYCLOAK_IMAGE" start-dev --import-realm
docker cp "$GATE_WORK/import" "$name:/opt/keycloak/data/"
docker start "$name"
wait_for 300 "Keycloak to publish its discovery document" has_status 200 "$issuer/.well-known/openid-configuration"
[ "$(curl -sS "$issuer/.well-known/openid-configuration" | jq -r .issuer)" = "$issuer" ] || fail "Keycloak's issuer is not $issuer"

mkdir -p "$GATE_WORK/home"
cat >"$GATE_WORK/home/minibrain.yaml" <<YAML
auth:
  oidc:
    issuer: $issuer
    client_id: minibrain
    label: Keycloak
    groups_claim: groups
  roles:
    minibrain-admins: admin
    ml-team: builder
YAML

export MINIBRAIN_HOME=$GATE_WORK/home MINIBRAIN_OIDC_CLIENT_SECRET=$client_secret
"$GATE_WORK/venv/bin/minibrain" serve --port "$minibrain_port" --no-browser >"$GATE_WORK/serve.log" 2>&1 &
cleanup "kill $!"
wait_for 180 "minibrain to answer /readyz" has_status 200 "$base/readyz"
[ "$(curl -sS "$base/api/auth/session" | jq -r .methods.oidc)" = Keycloak ] || fail "the sign-in page does not offer Keycloak"
[ "$(curl -sS "$base/api/auth/session" | jq -r .methods.local)" = false ] || fail "the password form shows next to single sign-on"

web=$GATES_ROOT/web
if [ ! -d "$web/node_modules" ]; then
    pnpm --dir "$web" install --frozen-lockfile
fi
if [ "$(uname -s)" = Linux ]; then
    pnpm --dir "$web" exec playwright install --with-deps chromium
else
    pnpm --dir "$web" exec playwright install chromium
fi
export GATE_BASE_URL=$base GATE_SSO_PASSWORD=$people_password GATE_PLAYWRIGHT_OUTPUT=$GATES_LOG_DIR/sso-playwright
pnpm --dir "$web" exec playwright test -c playwright.gates.config.ts

