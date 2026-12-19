{{- define "minibrain.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "minibrain.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 40 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 40 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 40 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "minibrain.selectorLabels" -}}
app.kubernetes.io/name: {{ include "minibrain.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "minibrain.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "minibrain.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "minibrain.image" -}}
{{- $version := .Chart.AppVersion -}}
{{- $tag := .Values.image.tag | default (ternary (printf "%s-cuda" $version) $version (eq .Values.image.variant "cuda")) -}}
{{- $repository := .Values.image.repository -}}
{{- if .Values.image.registry -}}
{{- $repository = printf "%s/%s" .Values.image.registry .Values.image.repository -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s:%s@%s" $repository $tag .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $repository $tag -}}
{{- end -}}
{{- end -}}

{{- define "minibrain.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- .Values.serviceAccount.name | default (include "minibrain.fullname" .) -}}
{{- else -}}
{{- .Values.serviceAccount.name | default "default" -}}
{{- end -}}
{{- end -}}

{{- define "minibrain.tokensSecret" -}}
{{- .Values.tokens.existingSecret | default (printf "%s-tokens" (include "minibrain.fullname" .)) -}}
{{- end -}}

{{- define "minibrain.databaseSecret" -}}
{{- .Values.database.existingSecret | default (printf "%s-database" (include "minibrain.fullname" .)) -}}
{{- end -}}

{{- define "minibrain.hasDatabase" -}}
{{- if or .Values.database.url .Values.database.existingSecret -}}true{{- end -}}
{{- end -}}

{{- define "minibrain.gatewayUrl" -}}
{{- printf "http://%s-gateway:%v" (include "minibrain.fullname" .) .Values.gateway.service.port -}}
{{- end -}}

{{- define "minibrain.coordinatorUrl" -}}
{{- printf "http://%s-coordinator:%v" (include "minibrain.fullname" .) .Values.coordinator.service.port -}}
{{- end -}}

{{- define "minibrain.poolResource" -}}
{{- printf "%s-worker-%s" (include "minibrain.fullname" .root) (regexReplaceAll "[^a-z0-9-]" .pool.name "-") | trunc 52 | trimAll "-" -}}
{{- end -}}

{{- define "minibrain.pools" -}}
{{- $pools := list -}}
{{- range .Values.pools -}}
{{- $pools = append $pools (mergeOverwrite (deepCopy $.Values.poolDefaults) .) -}}
{{- end -}}
{{- toJson $pools -}}
{{- end -}}

{{- define "minibrain.validate" -}}
{{- $replicas := int .Values.coordinator.replicas -}}
{{- if and (gt $replicas 1) (not (include "minibrain.hasDatabase" .)) -}}
{{- fail "coordinator.replicas above 1 needs Postgres: set database.url or database.existingSecret" -}}
{{- end -}}
{{- if and (gt $replicas 1) (not .Values.storage.s3.enabled) (not (hasKey .Values.config "storage")) -}}
{{- fail "coordinator.replicas above 1 needs artifacts in a bucket: set storage.s3 or config.storage" -}}
{{- end -}}
{{- if and .Values.storage.s3.enabled (hasKey .Values.config "storage") -}}
{{- fail "set the bucket in storage.s3 or in config.storage, not both" -}}
{{- end -}}
{{- $encryption := toString (dig "policy" "encryption" "local" (.Values.config | default dict)) -}}
{{- if and (gt $replicas 1) (not .Values.masterKey.existingSecret) (not (has $encryption (list "vault" "hsm" "kms"))) -}}
{{- fail "coordinator.replicas above 1 needs one master key for every coordinator: set masterKey.existingSecret, or config.policy.encryption to vault, hsm or kms" -}}
{{- end -}}
{{- $ingress := .Values.coordinator.ingress -}}
{{- if and $ingress.enabled $ingress.tls (not $ingress.trustedProxies) -}}
{{- fail "coordinator.ingress with tls needs coordinator.ingress.trustedProxies: the addresses the ingress controller connects from, so sign-in sees HTTPS and each client's address" -}}
{{- end -}}
{{- $seen := dict -}}
{{- $resources := dict -}}
{{- range .Values.pools -}}
{{- if not .name -}}
{{- fail "every entry in pools needs a name" -}}
{{- end -}}
{{- if not (regexMatch "^[a-z0-9]([a-z0-9._-]{0,61}[a-z0-9])?$" .name) -}}
{{- fail (printf "pool %s: pool names are up to 63 lowercase letters, digits, dots, dashes or underscores, and start and end with a letter or digit" .name) -}}
{{- end -}}
{{- if eq .name "local" -}}
{{- fail "pool local is the coordinator's own machine: name the pool something else" -}}
{{- end -}}
{{- if hasKey $seen .name -}}
{{- fail (printf "pool %s is listed twice" .name) -}}
{{- end -}}
{{- $_ := set $seen .name true -}}
{{- $resource := include "minibrain.poolResource" (dict "root" $ "pool" .) -}}
{{- if hasKey $resources $resource -}}
{{- fail (printf "pools %s and %s get the same Kubernetes name %s: rename one" (get $resources $resource) .name $resource) -}}
{{- end -}}
{{- $_ := set $resources $resource .name -}}
{{- end -}}
{{- end -}}

{{- define "minibrain.podSpec" -}}
serviceAccountName: {{ include "minibrain.serviceAccountName" . }}
automountServiceAccountToken: false
enableServiceLinks: false
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.podSecurityContext }}
securityContext:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{- define "minibrain.componentLabels" -}}
{{ include "minibrain.selectorLabels" .root }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "minibrain.componentPeer" -}}
- podSelector:
    matchLabels:
      {{- include "minibrain.componentLabels" . | nindent 6 }}
{{- end -}}

{{- define "minibrain.enginePorts" -}}
- port: 8300
  endPort: 8399
  protocol: TCP
{{- end -}}

{{- define "minibrain.dnsEgress" -}}
- ports:
    - port: 53
      protocol: UDP
    - port: 53
      protocol: TCP
{{- end -}}
