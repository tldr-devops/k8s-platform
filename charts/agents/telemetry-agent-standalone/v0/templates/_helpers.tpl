{{- define "telemetry-agent-standalone.resourceAttributes" -}}
{{- $global := .Values.global -}}
{{- $attrs := dict "k8s.cluster.name" $global.clusterName "deployment.environment.name" $global.environment -}}
{{- $pairs := list -}}
{{- range $key := keys $attrs | sortAlpha -}}
{{- $pairs = append $pairs (printf "%s=%s" $key (get $attrs $key)) -}}
{{- end -}}
{{- join "," $pairs -}}
{{- end -}}

{{- define "telemetry-agent-standalone.gatewayServiceName" -}}
{{- $name := "telemetry-gateway" -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
