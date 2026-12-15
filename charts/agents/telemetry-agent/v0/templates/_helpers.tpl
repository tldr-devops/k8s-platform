{{- define "telemetry.name" -}}
{{- .Release.Name | trunc 45 | trimSuffix "-" -}}
{{- end -}}

{{- define "telemetry.image" -}}
{{- printf "%s:%s%s" .Values.image.repository .Values.image.tag (ternary (printf "@%s" .Values.image.digest) "" (not (empty .Values.image.digest))) -}}
{{- end -}}

{{- define "telemetry.labels" -}}
app.kubernetes.io/name: platform-telemetry
app.kubernetes.io/instance: {{ .Release.Name | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service | quote }}
{{- end -}}

{{- define "telemetry.authSecretName" -}}
{{- default (default .Values.global.platform.telemetry.apiKeySecretName .Values.exporter.apiKeySecretName) .Values.exporter.authSecretRef.name -}}
{{- end -}}

{{- define "telemetry.env" -}}
{{- $root := .root -}}
- name: K8S_NODE_NAME
  valueFrom:
    fieldRef: {fieldPath: spec.nodeName}
- name: K8S_NODE_IP
  valueFrom:
    fieldRef: {fieldPath: status.hostIP}
- name: K8S_POD_NAME
  valueFrom:
    fieldRef: {fieldPath: metadata.name}
- name: K8S_NAMESPACE
  valueFrom:
    fieldRef: {fieldPath: metadata.namespace}
{{- if not .forward }}
{{- if eq $root.Values.exporter.backend "clickstack" }}
- name: CLICKSTACK_API_KEY
  valueFrom:
    secretKeyRef:
      name: {{ required "ClickStack exporter requires exporter.authSecretRef.name or exporter.apiKeySecretName" (include "telemetry.authSecretName" $root) | quote }}
      key: {{ if $root.Values.exporter.authSecretRef.name }}{{ $root.Values.exporter.authSecretRef.key | quote }}{{ else }}{{ $root.Values.exporter.apiKeySecretKey | quote }}{{ end }}
{{- else if (include "telemetry.authSecretName" $root) }}
- name: TELEMETRY_EXPORTER_AUTHORIZATION
  valueFrom:
    secretKeyRef:
      name: {{ include "telemetry.authSecretName" $root | quote }}
      key: {{ if $root.Values.exporter.authSecretRef.name }}{{ $root.Values.exporter.authSecretRef.key | quote }}{{ else }}{{ $root.Values.exporter.apiKeySecretKey | quote }}{{ end }}
{{- end }}
{{- end }}
{{- end -}}

{{- define "telemetry.backendExporterName" -}}
{{- if eq .Values.exporter.backend "clickstack" -}}otlp/clickstack{{- else -}}otlphttp/{{ .Values.exporter.backend }}{{- end -}}
{{- end -}}

{{- define "telemetry.exporter" -}}
{{- if eq .Values.exporter.backend "clickstack" }}
otlp/clickstack:
  endpoint: {{ required "exporter.endpoint must point to your ClickStack gateway" (default .Values.global.platform.telemetry.endpoint .Values.exporter.endpoint) | quote }}
  compression: gzip
  headers:
    authorization: "${env:CLICKSTACK_API_KEY}"
  tls:
    insecure: {{ .Values.exporter.insecure }}
    {{- if (default .Values.global.platform.telemetry.caSecretName .Values.exporter.caSecretName) }}
    ca_file: /etc/otel-ca/ca.crt
    {{- end }}
  retry_on_failure:
    enabled: true
    initial_interval: 1s
    max_interval: 30s
    max_elapsed_time: 0s
  sending_queue:
    enabled: true
    num_consumers: 4
    queue_size: 1000
    {{- if .persistent }}
    storage: file_storage
    {{- end }}
{{- else }}
otlphttp/{{ .Values.exporter.backend }}:
  endpoint: {{ required (printf "exporter.endpoint is required for the %s exporter" .Values.exporter.backend) (default .Values.global.platform.telemetry.endpoint .Values.exporter.endpoint) | quote }}
  {{- with .Values.exporter.signalEndpoints.traces }}
  traces_endpoint: {{ . | quote }}
  {{- end }}
  {{- with .Values.exporter.signalEndpoints.metrics }}
  metrics_endpoint: {{ . | quote }}
  {{- end }}
  {{- with .Values.exporter.signalEndpoints.logs }}
  logs_endpoint: {{ . | quote }}
  {{- end }}
  compression: gzip
  {{- if (include "telemetry.authSecretName" .) }}
  headers:
    authorization: "${env:TELEMETRY_EXPORTER_AUTHORIZATION}"
  {{- end }}
  tls:
    insecure: {{ .Values.exporter.insecure }}
    {{- if (default .Values.global.platform.telemetry.caSecretName .Values.exporter.caSecretName) }}
    ca_file: /etc/otel-ca/ca.crt
    {{- end }}
  retry_on_failure:
    enabled: true
    initial_interval: 1s
    max_interval: 30s
    max_elapsed_time: 0s
  sending_queue:
    enabled: true
    num_consumers: 4
    queue_size: 1000
    {{- if .persistent }}
    storage: file_storage
    {{- end }}
{{- end }}
{{- end -}}

{{- define "telemetry.agentExporter" -}}
{{- if .Values.cluster.enabled }}
otlp/gateway:
  endpoint: {{ printf "%s-cluster-collector:4317" (include "telemetry.name" .) | quote }}
  tls:
    insecure: true
  retry_on_failure:
    enabled: true
    initial_interval: 1s
    max_interval: 30s
    max_elapsed_time: 0s
  sending_queue:
    enabled: true
    num_consumers: 4
    queue_size: 1000
    {{- if .Values.agent.checkpoint.enabled }}
    storage: file_storage
    {{- end }}
{{- else }}
{{ include "telemetry.exporter" (dict "Values" .Values "persistent" .Values.agent.checkpoint.enabled) }}
{{- end }}
{{- end -}}

{{- define "telemetry.processors" -}}
memory_limiter:
  check_interval: 1s
  limit_percentage: 75
  spike_limit_percentage: 15
resource/platform:
  attributes:
    - key: k8s.cluster.name
      value: {{ .Values.global.clusterName | quote }}
      action: upsert
    - key: deployment.environment.name
      value: {{ .Values.global.environment | quote }}
      action: upsert
    {{- range $key, $value := .Values.resourceAttributes }}
    - key: {{ $key | quote }}
      value: {{ $value | quote }}
      action: upsert
    {{- end }}
batch:
  timeout: 5s
  send_batch_size: 1024
  send_batch_max_size: 2048
{{- end -}}
