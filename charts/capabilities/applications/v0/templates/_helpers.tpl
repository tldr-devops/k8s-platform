{{- define "applications.podSpec" -}}
{{- $root := .root -}}
{{- $podSpec := deepCopy (default (dict) .podSpec) -}}
{{- $platform := $root.Values.global.platform -}}
{{- $userNamespaces := $platform.security.userNamespaces.enabled -}}
{{- if $userNamespaces -}}
  {{- if and (hasKey $podSpec "hostUsers") (ne (get $podSpec "hostUsers") false) -}}
    {{- fail "global.platform.security.userNamespaces.enabled requires PodSpec.hostUsers=false; remove the conflicting hostUsers value" -}}
  {{- end -}}
  {{- $_ := set $podSpec "hostUsers" false -}}
{{- end -}}
{{- $runtimeClassName := $platform.scheduling.runtimeClassName -}}
{{- if $runtimeClassName -}}
  {{- if and (hasKey $podSpec "runtimeClassName") (ne (get $podSpec "runtimeClassName") $runtimeClassName) -}}
    {{- fail "PodSpec.runtimeClassName conflicts with global.platform.scheduling.runtimeClassName" -}}
  {{- end -}}
  {{- $nodeSelector := deepCopy (default (dict) $podSpec.nodeSelector) -}}
  {{- range $key, $value := $platform.scheduling.nodeSelector -}}
    {{- if and (hasKey $nodeSelector $key) (ne (toString (get $nodeSelector $key)) (toString $value)) -}}
      {{- fail (printf "PodSpec.nodeSelector conflicts with global.platform.scheduling.nodeSelector at key %s" $key) -}}
    {{- end -}}
    {{- $_ := set $nodeSelector $key $value -}}
  {{- end -}}
  {{- $_ := set $podSpec "runtimeClassName" $runtimeClassName -}}
  {{- $_ := set $podSpec "nodeSelector" $nodeSelector -}}
{{- end -}}
{{- toYaml $podSpec -}}
{{- end -}}
