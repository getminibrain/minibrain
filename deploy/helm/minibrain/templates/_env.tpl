{{- define "minibrain.gatewayTokenEnv" -}}
- name: MINIBRAIN_GATEWAY_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "minibrain.tokensSecret" . }}
      key: gateway-token
{{- end -}}

{{- define "minibrain.writableEnv" -}}
- name: HOME
  value: /data/home
- name: XDG_CACHE_HOME
  value: /data/home/.cache
- name: TORCHINDUCTOR_CACHE_DIR
  value: /data/home/.cache/torchinductor
- name: CUDA_CACHE_PATH
  value: /data/home/.nv/ComputeCache
- name: PYTHONDONTWRITEBYTECODE
  value: "1"
{{- end -}}

{{- define "minibrain.tmpVolume" -}}
{{- $found := dict -}}
{{- with .Values.tmp.medium -}}
{{- $_ := set $found "medium" . -}}
{{- end -}}
{{- with .Values.tmp.sizeLimit -}}
{{- $_ := set $found "sizeLimit" . -}}
{{- end -}}
- name: tmp
  emptyDir: {{ toJson $found }}
{{- end -}}

{{- define "minibrain.sharedEnv" }}
{{ include "minibrain.writableEnv" . }}
{{- if .Values.config }}
- name: MINIBRAIN_CONFIG
  value: /etc/minibrain/minibrain.yaml
{{- end }}
{{- if .Values.metrics.enabled }}
- name: MINIBRAIN_METRICS_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "minibrain.tokensSecret" . }}
      key: metrics-token
{{- end }}
{{- end -}}

{{- define "minibrain.offlineEnv" -}}
{{- if .Values.offline }}
- name: MINIBRAIN_OFFLINE
  value: "1"
- name: HF_HUB_OFFLINE
  value: "1"
- name: HF_DATASETS_OFFLINE
  value: "1"
{{- end }}
{{- end -}}

{{- define "minibrain.storageEnv" -}}
{{- with .Values.storage.s3 }}
{{- if .enabled }}
- name: MINIBRAIN_STORAGE_KIND
  value: s3
- name: MINIBRAIN_STORAGE_ENDPOINT
  value: {{ required "storage.s3.endpoint is required" .endpoint | quote }}
- name: MINIBRAIN_STORAGE_BUCKET
  value: {{ required "storage.s3.bucket is required" .bucket | quote }}
- name: MINIBRAIN_STORAGE_PREFIX
  value: {{ .prefix | quote }}
{{- if .region }}
- name: MINIBRAIN_STORAGE_REGION
  value: {{ .region | quote }}
{{- end }}
- name: MINIBRAIN_STORAGE_ACCESS_KEY
  value: {{ required "storage.s3.accessKey is required" .accessKey | quote }}
- name: MINIBRAIN_STORAGE_S3_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ required "storage.s3.existingSecret is required" .existingSecret }}
      key: {{ .existingSecretKey }}
{{- end }}
{{- end }}
{{- end -}}

{{- define "minibrain.coordinatorEnv" -}}
{{ include "minibrain.gatewayTokenEnv" . }}
- name: MINIBRAIN_GATEWAY_URL
  value: {{ include "minibrain.gatewayUrl" . | quote }}
- name: MINIBRAIN_WORKER_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "minibrain.tokensSecret" . }}
      key: worker-token
{{- with .Values.coordinator.ingress.trustedProxies }}
- name: MINIBRAIN_TRUSTED_PROXIES
  value: {{ join "," . | quote }}
{{- end }}
{{- if include "minibrain.hasDatabase" . }}
- name: MINIBRAIN_DATABASE_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "minibrain.databaseSecret" . }}
      key: {{ .Values.database.existingSecretKey }}
{{- end }}
{{- include "minibrain.storageEnv" . }}
{{- if .Values.masterKey.existingSecret }}
- name: MINIBRAIN_MASTER_KEY_FILE
  value: /run/secrets/minibrain/master-key/master.key
{{- end }}
{{- if .Values.admin.email }}
- name: MINIBRAIN_ADMIN_EMAIL
  value: {{ .Values.admin.email | quote }}
- name: MINIBRAIN_ADMIN_PASSWORD_FILE
  value: /run/secrets/minibrain/admin/password
{{- end }}
{{- include "minibrain.sharedEnv" . }}
{{- include "minibrain.offlineEnv" . }}
{{- with .Values.coordinator.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "minibrain.gatewayEnv" -}}
{{ include "minibrain.gatewayTokenEnv" . }}
{{- with .Values.gateway.concurrency }}
- name: MINIBRAIN_GATEWAY_CONCURRENCY
  value: {{ . | quote }}
{{- end }}
{{- include "minibrain.sharedEnv" . }}
{{- with .Values.gateway.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "minibrain.workerEnv" -}}
- name: POD_IP
  valueFrom:
    fieldRef:
      fieldPath: status.podIP
{{ include "minibrain.writableEnv" .root }}
{{- if .pool.joinTokenSecret }}
- name: MINIBRAIN_JOIN_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ .pool.joinTokenSecret }}
      key: {{ .pool.joinTokenSecretKey }}
      optional: true
{{- end }}
{{- include "minibrain.offlineEnv" .root }}
{{- with .pool.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "minibrain.coordinatorMounts" -}}
- name: data
  mountPath: /data
- name: tmp
  mountPath: /tmp
{{- if .Values.config }}
- name: config
  mountPath: /etc/minibrain
  readOnly: true
{{- end }}
{{- if .Values.masterKey.existingSecret }}
- name: master-key
  mountPath: /run/secrets/minibrain/master-key
  readOnly: true
{{- end }}
{{- if .Values.admin.email }}
- name: admin-password
  mountPath: /run/secrets/minibrain/admin
  readOnly: true
{{- end }}
{{- if .Values.coordinator.models.existingClaim }}
- name: models
  mountPath: /models
  readOnly: true
{{- end }}
{{- end -}}

{{- define "minibrain.coordinatorVolumes" -}}
{{ include "minibrain.tmpVolume" . }}
{{- if not .Values.coordinator.persistence.enabled }}
- name: data
  emptyDir: {}
{{- end }}
{{- if .Values.config }}
- name: config
  configMap:
    name: {{ include "minibrain.fullname" . }}-config
{{- end }}
{{- if .Values.masterKey.existingSecret }}
- name: master-key
  secret:
    secretName: {{ .Values.masterKey.existingSecret }}
    defaultMode: 0440
    items:
      - key: {{ .Values.masterKey.existingSecretKey }}
        path: master.key
{{- end }}
{{- if .Values.admin.email }}
- name: admin-password
  secret:
    secretName: {{ required "admin.existingSecret is required with admin.email" .Values.admin.existingSecret }}
    defaultMode: 0440
    items:
      - key: {{ .Values.admin.existingSecretKey }}
        path: password
{{- end }}
{{- if .Values.coordinator.models.existingClaim }}
- name: models
  persistentVolumeClaim:
    claimName: {{ .Values.coordinator.models.existingClaim }}
    readOnly: true
{{- end }}
{{- end -}}

{{- define "minibrain.gatewayMounts" -}}
- name: data
  mountPath: /data
- name: tmp
  mountPath: /tmp
{{- if .Values.config }}
- name: config
  mountPath: /etc/minibrain
  readOnly: true
{{- end }}
{{- end -}}

{{- define "minibrain.gatewayVolumes" -}}
- name: data
  emptyDir: {}
{{ include "minibrain.tmpVolume" . }}
{{- if .Values.config }}
- name: config
  configMap:
    name: {{ include "minibrain.fullname" . }}-config
{{- end }}
{{- end -}}
