#!/usr/bin/env bash
set -euo pipefail

readonly KEYCLOAK_IMAGE="${KEYCLOAK_IMAGE:-quay.io/keycloak/keycloak:26.8.2}"
readonly PROXY_IMAGE="${PROXY_IMAGE:-quay.io/oauth2-proxy/oauth2-proxy:v7.15.6}"
readonly KC_PORT="${KC_PORT:-8180}"
readonly MB_PORT="${MB_PORT:-8288}"
readonly PROXY_PORT="${PROXY_PORT:-4180}"
readonly KC_URL="http://localhost:${KC_PORT}"
readonly MB_URL="http://localhost:${MB_PORT}"
readonly KEYCLOAK="mb-sso-keycloak"
readonly PROXY="mb-sso-oauth2-proxy"
readonly CLIENT_SECRET="mb-sso-client-secret"
readonly PROXY_CLIENT_SECRET="mb-sso-proxy-client-secret"
readonly COOKIE_SECRET="mb-sso-cookie-secret-32-bytes!!!"
readonly USER_PASSWORD="minibrain-sso-1"
readonly SAML_ENTITY="${KC_URL}/realms/corp"

usage() {
  cat >&2 <<EOF
Usage:
  sso_keycloak.sh up       Keycloak on ${KC_URL}: realm corp (OIDC) and realm saml-idp (SAML, brokered by corp)
  sso_keycloak.sh proxy    oauth2-proxy on http://localhost:${PROXY_PORT} in front of minibrain on ${MB_URL}
  sso_keycloak.sh config   Print the minibrain.yaml and environment for single sign-on
  sso_keycloak.sh down     Remove every mb-sso-* container

Users in realm corp (password ${USER_PASSWORD}):
  ada         ada@corp.example         minibrain-admins
  grace       grace@corp.example       ml-team
  nobody      nobody@corp.example      no group
  unverified  unverified@corp.example  ml-team, email not verified
Users in realm saml-idp, reached through "saml-idp" on the Keycloak sign-in page:
  sam         sam@saml.example         ml-team
  sara        sara@saml.example        minibrain-admins

KC_PORT, MB_PORT and PROXY_PORT move the ports. Keycloak's admin console: ${KC_URL}/admin (admin / admin).
EOF
  exit 2
}

kc() {
  docker exec -i "$KEYCLOAK" /opt/keycloak/bin/kcadm.sh "$@"
}

id_of() {
  kc get "$1" -r "$2" -q "$3" --fields id --format csv --noquotes | head -n1
}

wait_for() {
  local url="$1"
  for _ in $(seq 1 120); do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then
      return 0
    fi
    sleep 1
  done
  echo "Timed out waiting for $url" >&2
  exit 1
}

groups_mapper() {
  cat <<'JSON'
{"name": "groups", "protocol": "openid-connect", "protocolMapper": "oidc-group-membership-mapper",
 "config": {"claim.name": "groups", "full.path": "false", "id.token.claim": "true", "access.token.claim": "true",
            "userinfo.token.claim": "true", "introspection.token.claim": "true"}}
JSON
}

oidc_client() {
  local client_id="$1" secret="$2" redirect="$3"
  kc create clients -r corp -f - <<JSON
{"clientId": "${client_id}", "enabled": true, "protocol": "openid-connect", "publicClient": false,
 "secret": "${secret}", "standardFlowEnabled": true, "directAccessGrantsEnabled": false,
 "redirectUris": ["${redirect}"], "webOrigins": ["+"],
 "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": "+"},
 "protocolMappers": [$(groups_mapper)]}
JSON
}

add_user() {
  local realm="$1" name="$2" email="$3" verified="$4" first="$5" last="$6"
  shift 6
  kc create users -r "$realm" -s "username=${name}" -s "email=${email}" -s "emailVerified=${verified}" \
    -s "firstName=${first}" -s "lastName=${last}" -s enabled=true
  kc set-password -r "$realm" --username "$name" --new-password "$USER_PASSWORD"
  local user_id group group_id
  user_id="$(id_of users "$realm" "username=${name}")"
  for group in "$@"; do
    group_id="$(id_of groups "$realm" "search=${group}")"
    kc update "users/${user_id}/groups/${group_id}" -r "$realm" -n
  done
}

corp_realm() {
  kc create realms -s realm=corp -s enabled=true -s verifyEmail=false
  kc create groups -r corp -s name=minibrain-admins
  kc create groups -r corp -s name=ml-team
  oidc_client minibrain "$CLIENT_SECRET" "${MB_URL}/api/auth/oidc/callback"
  oidc_client oauth2-proxy "$PROXY_CLIENT_SECRET" "http://localhost:${PROXY_PORT}/oauth2/callback"
  add_user corp ada ada@corp.example true Ada Lovelace minibrain-admins
  add_user corp grace grace@corp.example true Grace Hopper ml-team
  add_user corp nobody nobody@corp.example true No Body
  add_user corp unverified unverified@corp.example false Un Verified ml-team
}

saml_realm() {
  kc create realms -s realm=saml-idp -s enabled=true
  kc create groups -r saml-idp -s name=minibrain-admins
  kc create groups -r saml-idp -s name=ml-team
  kc create clients -r saml-idp -f - <<JSON
{"clientId": "${SAML_ENTITY}", "enabled": true, "protocol": "saml",
 "redirectUris": ["${KC_URL}/realms/corp/broker/saml-idp/endpoint"],
 "attributes": {"saml.client.signature": "false", "saml.server.signature": "true",
                "saml.assertion.signature": "true", "saml_force_name_id_format": "true",
                "saml_name_id_format": "username",
                "saml_assertion_consumer_url_post": "${KC_URL}/realms/corp/broker/saml-idp/endpoint"},
 "protocolMappers": [
   {"name": "email", "protocol": "saml", "protocolMapper": "saml-user-property-mapper",
    "config": {"user.attribute": "email", "attribute.name": "email", "attribute.nameformat": "Basic"}},
   {"name": "firstName", "protocol": "saml", "protocolMapper": "saml-user-property-mapper",
    "config": {"user.attribute": "firstName", "attribute.name": "firstName", "attribute.nameformat": "Basic"}},
   {"name": "lastName", "protocol": "saml", "protocolMapper": "saml-user-property-mapper",
    "config": {"user.attribute": "lastName", "attribute.name": "lastName", "attribute.nameformat": "Basic"}},
   {"name": "groups", "protocol": "saml", "protocolMapper": "saml-group-membership-mapper",
    "config": {"attribute.name": "groups", "attribute.nameformat": "Basic", "full.path": "false",
               "single": "true"}}]}
JSON
  add_user saml-idp sam sam@saml.example true Sam Saml ml-team
  add_user saml-idp sara sara@saml.example true Sara Saml minibrain-admins
}

attribute_mapper() {
  local name="$1" attribute="$2" user_attribute="$3"
  kc create identity-provider/instances/saml-idp/mappers -r corp -f - <<JSON
{"name": "${name}", "identityProviderAlias": "saml-idp", "identityProviderMapper": "saml-user-attribute-idp-mapper",
 "config": {"syncMode": "FORCE", "attribute.name": "${attribute}", "user.attribute": "${user_attribute}"}}
JSON
}

group_mapper() {
  local group="$1"
  kc create identity-provider/instances/saml-idp/mappers -r corp -f - <<JSON
{"name": "group ${group}", "identityProviderAlias": "saml-idp",
 "identityProviderMapper": "saml-advanced-group-idp-mapper",
 "config": {"syncMode": "FORCE", "attributes": "[{\"key\":\"groups\",\"value\":\"${group}\"}]",
            "are.attribute.values.regex": "false", "group": "/${group}"}}
JSON
}

broker_config() {
  python3 -c '
import json, sys
found = json.load(sys.stdin)
found.update({
    "principalType": "SUBJECT",
    "nameIDPolicyFormat": "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent",
    "postBindingResponse": "true",
    "postBindingAuthnRequest": "true",
    "validateSignature": "true",
    "wantAssertionsSigned": "true",
    "syncMode": "FORCE",
    "entityId": sys.argv[1],
})
print(json.dumps(found))
' "$SAML_ENTITY"
}

saml_broker() {
  local descriptor="http://localhost:8080/realms/saml-idp/protocol/saml/descriptor"
  local config
  config="$(kc create identity-provider/import-config -r corp -s providerId=saml -s "fromUrl=${descriptor}" -o \
    | broker_config)"
  kc create identity-provider/instances -r corp -f - <<JSON
{"alias": "saml-idp", "displayName": "saml-idp", "providerId": "saml", "enabled": true, "trustEmail": true,
 "firstBrokerLoginFlowAlias": "first broker login", "config": ${config}}
JSON
  attribute_mapper email email email
  attribute_mapper firstName firstName firstName
  attribute_mapper lastName lastName lastName
  group_mapper minibrain-admins
  group_mapper ml-team
}

up() {
  if docker ps -a --format '{{.Names}}' | grep -qx "$KEYCLOAK"; then
    echo "$KEYCLOAK exists; run: $0 down" >&2
    exit 1
  fi
  docker run -d --name "$KEYCLOAK" -p "127.0.0.1:${KC_PORT}:8080" \
    -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e KC_BOOTSTRAP_ADMIN_PASSWORD=admin \
    -e "KC_HOSTNAME=${KC_URL}" -e KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true \
    "$KEYCLOAK_IMAGE" start-dev >/dev/null
  wait_for "${KC_URL}/realms/master"
  kc config credentials --server http://localhost:8080 --realm master --user admin --password admin
  corp_realm
  saml_realm
  saml_broker
  echo "Keycloak is ready on ${KC_URL}."
  config
}

proxy() {
  docker run -d --name "$PROXY" -p "127.0.0.1:${PROXY_PORT}:4180" \
    --add-host host.docker.internal:host-gateway \
    "$PROXY_IMAGE" \
    --http-address=0.0.0.0:4180 \
    --provider=keycloak-oidc \
    --client-id=oauth2-proxy \
    --client-secret="$PROXY_CLIENT_SECRET" \
    --oidc-issuer-url="${KC_URL}/realms/corp" \
    --skip-oidc-discovery \
    --login-url="${KC_URL}/realms/corp/protocol/openid-connect/auth" \
    --redeem-url="http://host.docker.internal:${KC_PORT}/realms/corp/protocol/openid-connect/token" \
    --oidc-jwks-url="http://host.docker.internal:${KC_PORT}/realms/corp/protocol/openid-connect/certs" \
    --redirect-url="http://localhost:${PROXY_PORT}/oauth2/callback" \
    --code-challenge-method=S256 \
    --email-domain='*' \
    --cookie-secret="$COOKIE_SECRET" \
    --cookie-secure=false \
    --pass-user-headers=true \
    --skip-provider-button=true \
    --upstream="http://host.docker.internal:${MB_PORT}/" >/dev/null
  wait_for "http://localhost:${PROXY_PORT}/ping"
  echo "oauth2-proxy is ready on http://localhost:${PROXY_PORT}, in front of ${MB_URL}."
}

config() {
  cat <<EOF

Start minibrain from a fresh home:

  export MINIBRAIN_HOME=\$(mktemp -d)
  export MINIBRAIN_OIDC_CLIENT_SECRET=${CLIENT_SECRET}
  cat > \$MINIBRAIN_HOME/minibrain.yaml <<'YAML'
auth:
  oidc:
    issuer: ${KC_URL}/realms/corp
    client_id: minibrain
    label: Keycloak
    groups_claim: groups
  roles:
    minibrain-admins: admin
    ml-team: builder
YAML
  uv run minibrain serve --port ${MB_PORT} --no-browser

For the proxy test, run "$0 proxy", serve with --host 0.0.0.0, and add under auth the address
minibrain sees oauth2-proxy connect from (its log shows it):

  proxy:
    addresses: [127.0.0.1/32]
EOF
}

down() {
  docker ps -a --format '{{.Names}}' | grep '^mb-sso-' | xargs -r docker rm -f
}

case "${1:-}" in
  up) up ;;
  proxy) proxy ;;
  config) config ;;
  down) down ;;
  help | *) usage ;;
esac
