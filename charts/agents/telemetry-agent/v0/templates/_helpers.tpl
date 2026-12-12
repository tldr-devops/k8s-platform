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

{{- define "telemetry.env" -}}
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
- name: CLICKSTACK_API_KEY
  valueFrom:
    secretKeyRef:
      name: {{ required "exporter.apiKeySecretName is required" (default .Values.global.platform.telemetry.apiKeySecretName .Values.exporter.apiKeySecretName) | quote }}
      key: {{ required "exporter.apiKeySecretKey is required" .Values.exporter.apiKeySecretKey | quote }}
{{- end -}}

{{- define "telemetry.exporter" -}}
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
batch:
  timeout: 5s
  send_batch_size: 1024
  send_batch_max_size: 2048
{{- end -}}
