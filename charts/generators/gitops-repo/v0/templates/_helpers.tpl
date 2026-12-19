{{- /* Preserve intentional empty scheduling maps/lists in sparse defaults. */ -}}
{{- define "gitopsRepo.mergeGlobal" -}}
{{- $base := .base -}}
{{- $overlay := .overlay -}}
{{- if not (kindIs "map" $base) }}{{ $base = dict }}{{ end -}}
{{- if not (kindIs "map" $overlay) }}{{ $overlay = dict }}{{ end -}}
{{- $merged := mustMergeOverwrite (deepCopy $base) (deepCopy $overlay) -}}
{{- $overlayPlatform := dig "platform" dict $overlay -}}
{{- if kindIs "map" $overlayPlatform -}}
  {{- $overlayScheduling := dig "scheduling" dict $overlayPlatform -}}
  {{- if kindIs "map" $overlayScheduling -}}
    {{- $mergedPlatform := dig "platform" dict $merged -}}
    {{- if not (kindIs "map" $mergedPlatform) -}}
      {{- $mergedPlatform = dict -}}
      {{- $_ := set $merged "platform" $mergedPlatform -}}
    {{- end -}}
    {{- $mergedScheduling := dig "scheduling" dict $mergedPlatform -}}
    {{- if not (kindIs "map" $mergedScheduling) -}}
      {{- $mergedScheduling = dict -}}
      {{- $_ := set $mergedPlatform "scheduling" $mergedScheduling -}}
    {{- end -}}
    {{- range $key := list "nodeSelector" "tolerations" -}}
      {{- if hasKey $overlayScheduling $key -}}
        {{- $value := index $overlayScheduling $key -}}
        {{- if or (eq $key "tolerations") (and (eq $key "nodeSelector") (empty $value)) -}}
          {{- $_ := set $mergedScheduling $key (deepCopy $value) -}}
        {{- end -}}
      {{- end -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- toYaml $merged -}}
{{- end -}}
