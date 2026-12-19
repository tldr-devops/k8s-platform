{{- define "cloudflared.name" -}}
{{- default (printf "%s-cloudflared" .Release.Name) .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- define "cloudflared.selector" -}}
app.kubernetes.io/name: cloudflared
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end -}}
{{- define "cloudflared.labels" -}}
{{- $labels := include "platform.labels" . | fromYaml -}}
{{- $_ := set $labels "app.kubernetes.io/name" "cloudflared" -}}
{{- $_ := set $labels "app.kubernetes.io/instance" .Release.Name -}}
{{- $_ := set $labels "app.kubernetes.io/component" "public-tunnel" -}}
{{- toYaml $labels -}}
{{- end -}}
{{- define "cloudflared.settings" -}}
{{- $network := dig "platform" "network" (dict) .Values.global -}}
{{- $public := dig "gateways" "public" (dict) $network -}}
{{- $origin := deepCopy .Values.origin -}}
{{- $_ := set $origin "serviceName" (coalesce $origin.serviceName (get $public "serviceName") "cilium-gateway-public") -}}
{{- $_ := set $origin "namespace" (coalesce $origin.namespace (get $public "namespace") "networking") -}}
{{- $hostnames := .Values.hostnames -}}
{{- $routes := get $network "routes" | default (dict) -}}
{{- if not $hostnames -}}
{{- range $name, $route := $routes -}}
{{- if and (or (not (hasKey $route "enabled")) $route.enabled) (eq (get $route "exposure") "public") -}}
{{- if and (eq (get $route "auth") "none") (not (get $route "anonymousAllowed")) -}}{{ fail (printf "cloudflared: public route %s lacks authentication or anonymousAllowed approval" $name) }}{{- end -}}
{{- $hostnames = append $hostnames (required (printf "cloudflared: public route %s needs hostname" $name) (get $route "hostname")) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- range $name, $route := $routes -}}
{{- if and (ne (get $route "exposure") "public") (has (get $route "hostname") $hostnames) -}}{{ fail (printf "cloudflared: hostname for private route %s cannot be published" $name) }}{{- end -}}
{{- end -}}
{{- toYaml (dict "origin" $origin "hostnames" (uniq $hostnames) "clusterDomain" (default "cluster.local" (get $network "clusterDomain"))) -}}
{{- end -}}
{{- /* Null means inherit; never use `default` for booleans, counts or lists. */ -}}
{{- define "cloudflared.workload" -}}
{{- $scheduling := dig "platform" "scheduling" (dict) .Values.global -}}
{{- $nodeSelector := mergeOverwrite (dict "kubernetes.io/os" "linux") (deepCopy (get $scheduling "nodeSelector" | default (dict))) -}}
{{- $settings := dict
    "replicas" (dig "platform" "availability" "replicas" 2 .Values.global)
    "nodeSelector" $nodeSelector
    "tolerations" (dig "platform" "scheduling" "tolerations" (list) .Values.global)
    "imagePullSecrets" (dig "platform" "registry" "imagePullSecrets" (list) .Values.global)
    "priorityClassName" (dig "platform" "scheduling" "priorityClassName" "" .Values.global)
    "runtimeClassName" (dig "platform" "scheduling" "runtimeClassName" "" .Values.global)
    "userNamespaces" (dig "platform" "security" "userNamespaces" "enabled" false .Values.global)
    "pdb" (dig "platform" "availability" "pdb" "enabled" true .Values.global)
    "pdbMaxUnavailable" (dig "platform" "availability" "pdb" "maxUnavailable" 1 .Values.global)
    "topologyKey" (dig "platform" "scheduling" "topologyKey" "kubernetes.io/hostname" .Values.global)
    "whenUnsatisfiable" (dig "platform" "scheduling" "whenUnsatisfiable" "ScheduleAnyway" .Values.global) -}}
{{- range $key := list "replicas" "nodeSelector" "tolerations" "imagePullSecrets" "priorityClassName" "runtimeClassName" "userNamespaces" -}}
{{- $local := get $.Values $key -}}
{{- if not (kindIs "invalid" $local) -}}{{- $_ := set $settings $key $local -}}{{- end -}}
{{- end -}}
{{- if not (kindIs "invalid" .Values.availability.pdb) -}}{{- $_ := set $settings "pdb" .Values.availability.pdb -}}{{- end -}}
{{- toYaml $settings -}}
{{- end -}}
{{- define "cloudflared.validate" -}}
{{- $settings := include "cloudflared.settings" . | fromYaml -}}
{{- $workload := include "cloudflared.workload" . | fromYaml -}}
{{- if and $workload.userNamespaces (not (semverCompare ">=1.36.0" .Capabilities.KubeVersion.Version)) -}}
{{- fail "cloudflared: userNamespaces requires Kubernetes >=1.36.0, where hostUsers is stable; no compatibility fallback is rendered" -}}
{{- end -}}
{{- if and (eq $workload.runtimeClassName "runsc") (ne (get $workload.nodeSelector "platform.example.org/runtime") "gvisor") -}}
{{- fail "cloudflared: runtimeClassName runsc requires nodeSelector platform.example.org/runtime=gvisor; no runtime fallback is rendered" -}}
{{- end -}}
{{- if eq (dig "platform" "network" "gateways" "public" "driver" "envoyGateway" .Values.global) "cilium" -}}
{{- fail "cloudflared: select the public Envoy Gateway ClusterIP profile; a shared Cilium ingress identity cannot enforce the required per-Gateway egress boundary" -}}
{{- end -}}
{{- if ne (dig "platform" "network" "gateways" "public" "serviceType" "ClusterIP" .Values.global) "ClusterIP" -}}
{{- fail "cloudflared: public Envoy Gateway serviceType must be ClusterIP for tunnel-only exposure" -}}
{{- end -}}
{{- $_ := required "cloudflared: tunnel.existingSecret is required" .Values.tunnel.existingSecret -}}
{{- if eq .Values.mode "local" -}}
{{- $_ := required "cloudflared: tunnel.id is required in local mode" .Values.tunnel.id -}}
{{- if not $settings.hostnames -}}{{ fail "cloudflared: local mode requires explicit public hostnames or enabled shared public routes" }}{{- end -}}
{{- if and (eq .Values.origin.scheme "https") (not .Values.origin.serverName) -}}{{ fail "cloudflared: origin.serverName is required for verified origin TLS" }}{{- end -}}
{{- if and (eq .Values.origin.scheme "http") (not .Values.origin.allowPlaintext) -}}{{ fail "cloudflared: HTTP origin requires origin.allowPlaintext=true" }}{{- end -}}
{{- end -}}
{{- if regexMatch "(^|-)private($|-)" $settings.origin.serviceName -}}{{ fail "cloudflared must target the public Gateway, never a private Gateway" }}{{- end -}}
{{- end -}}
