{{- define "platform.labels" -}}
{{- $prefix := .Values.global.platform.labels.prefix -}}
{{- $labels := deepCopy .Values.global.platform.labels.common -}}
{{- $_ := set $labels "app.kubernetes.io/managed-by" .Release.Service -}}
{{- $_ := set $labels "app.kubernetes.io/part-of" "k8s-platform" -}}
{{- $_ := set $labels (printf "%s/cluster" $prefix) .Values.global.clusterName -}}
{{- $_ := set $labels (printf "%s/environment" $prefix) .Values.global.environment -}}
{{- range $key, $value := .Values.global.platform.tenancy -}}
{{- if $value }}{{ $_ := set $labels (printf "%s/%s" $prefix (kebabcase $key)) $value }}{{ end -}}
{{- end -}}
{{- $_ := set $labels (printf "%s/cloud-provider" $prefix) .Values.global.platform.cloud.provider -}}
{{- with .Values.global.platform.cloud.region }}{{ $_ := set $labels (printf "%s/region" $prefix) . }}{{ end -}}
{{- toYaml $labels -}}
{{- end -}}

{{- define "platform.annotations" -}}
{{- if .Values.retainOnDelete }}
helm.sh/resource-policy: keep
argocd.argoproj.io/sync-options: Prune=confirm,Delete=confirm
{{- else }}
{}
{{- end }}
{{- end -}}

{{- define "platform.production" -}}
{{- if has .Values.global.environment (list "production" "prod") }}true{{ end -}}
{{- end -}}

{{- define "platform.name" -}}
{{- if or (gt (len .) 48) (not (regexMatch "^[a-z]([a-z0-9-]*[a-z0-9])?$" .)) -}}
{{- fail (printf "service name %q must be a lowercase DNS label, begin with a letter, and contain at most 48 characters" .) -}}
{{- end -}}
{{- . -}}
{{- end -}}

{{- define "platform.storageClass" -}}
{{- default .root.Values.global.storageClass .local -}}
{{- end -}}
{{- define "platform.globalValues" -}}
{{- toYaml (mergeOverwrite (deepCopy .root.Values.global) (default (dict) .overrides)) -}}
{{- end -}}

{{- /* A single route inventory feeds HTTPRoute, internal DNS and tunnel allowlists. */ -}}
{{- define "platform.routeCatalog" -}}
{{- $routes := deepCopy .Values.global.platform.network.routes -}}
{{- $id := .Values.global.platform.identity -}}
{{- if $id.enabled -}}
  {{- $base := urlParse (required "identity.baseURL is required when identity.enabled" $id.baseURL) -}}
  {{- $argo := urlParse (required "identity.argocd.url is required when identity.enabled" $id.argocd.url) -}}
  {{- if or (ne $base.scheme "https") (ne $argo.scheme "https") }}{{ fail "Identity endpoints must use HTTPS" }}{{ end -}}
  {{- if hasKey $routes "authentik" }}{{ fail "route name authentik is reserved for identity integration" }}{{ end -}}
  {{- if hasKey $routes "argocd" }}{{ fail "route name argocd is reserved for identity integration" }}{{ end -}}
  {{- $_ := set $routes "authentik" (dict "enabled" true "hostname" $base.host "namespace" $id.namespace "exposure" "private" "service" (dict "name" "authentik-server" "port" 80 "targetPort" 9000) "podSelector" (dict "app.kubernetes.io/name" "authentik" "app.kubernetes.io/component" "server") "path" "/" "auth" "none" "anonymousAllowed" true) -}}
  {{- $_ := set $routes "argocd" (dict "enabled" true "hostname" $argo.host "namespace" $id.argocd.namespace "exposure" "private" "service" (dict "name" "argocd-server" "port" 80 "targetPort" 8080) "podSelector" (dict "app.kubernetes.io/name" "argocd-server") "path" "/" "auth" "oidc" "oidcConfigured" true) -}}
{{- end -}}
{{- $hosts := dict -}}
{{- range $name, $r := $routes -}}
  {{- if or (not (hasKey $r "enabled")) $r.enabled -}}
    {{- if and (eq (default "oidc" $r.auth) "oidc") (not (default false $r.oidcConfigured)) }}{{ fail (printf "Route %s: configure native application OIDC and acknowledge oidcConfigured=true; an HTTPRoute cannot configure application login" $name) }}{{ end -}}
    {{- $host := required (printf "route %s requires hostname" $name) $r.hostname -}}
    {{- if not (regexMatch "^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$" $host) }}{{ fail "Route hostname must be a DNS name without scheme, port, wildcard or path" }}{{ end -}}
    {{- if hasKey $hosts $host }}{{ fail (printf "Duplicate route hostname %s" $host) }}{{ end -}}
    {{- $_ := set $hosts $host true -}}
    {{- if and (eq (default "oidc" $r.auth) "none") (not (default false $r.anonymousAllowed)) }}{{ fail (printf "Anonymous route %s requires anonymousAllowed=true" $name) }}{{ end -}}
  {{- end -}}
{{- end -}}
{{- toJson $routes -}}
{{- end -}}
