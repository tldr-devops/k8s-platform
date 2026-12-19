{{- /* Apply the shared global contract once for both Argo and Flux output. */ -}}
{{- /* Keep manual and preset/catalog application selection identical across controllers. */ -}}
{{- define "platformApps.selectedApplications" -}}
{{- $cluster := .cluster -}}
{{- $values := .root.Values -}}
{{- $apps := default (list) (index $values.applications $cluster.name) -}}
{{- range $recipeName, $recipe := $values.catalog -}}
  {{- $recipeEnabled := or
    $recipe.enabled
    (and (eq $values.preset "minimal") (or (eq $recipeName "gatewayCrdsGit") (eq $recipeName "otelCollectorHelmDaemonSet")))
    (and (eq $values.preset "secure-baseline") (or (eq $recipeName "security") (eq $recipeName "tenants"))) -}}
  {{- if $recipeEnabled -}}
    {{- $apps = append $apps (dict "name" $recipe.name "namespace" $recipe.namespace "release" $recipe.release "source" $recipe.source "values" $recipe.values "platformDefaults" (default "" $recipe.platformDefaults)) -}}
  {{- end -}}
{{- end -}}
{{- toYaml $apps -}}
{{- end -}}

{{- define "platformApps.mergeGlobal" -}}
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

{{- define "platformApps.resolvedApplication" -}}
{{- $root := .root -}}
{{- $app := .app -}}
{{- $global := deepCopy $root.Values.global -}}
{{- $namespaceOverlay := default dict (index $root.Values.namespaceDefaults $app.namespace) -}}
{{- $unitOverlay := default dict (index $root.Values.unitDefaults $app.name) -}}
{{- $appValues := default dict $app.values -}}
{{- $explicitGlobal := dict -}}
{{- if and (kindIs "map" $appValues) (kindIs "map" (index $appValues "global")) -}}
  {{- $explicitGlobal = index $appValues "global" -}}
{{- end -}}
{{- range $overlay := list $namespaceOverlay $unitOverlay $explicitGlobal -}}
  {{- $global = include "platformApps.mergeGlobal" (dict "base" $global "overlay" $overlay) | fromYaml -}}
{{- end -}}
{{- $values := deepCopy $appValues -}}
{{- $adapter := default "" $app.platformDefaults -}}
{{- if $adapter -}}
  {{- $projectedGlobal := dict "clusterName" $global.clusterName "environment" $global.environment -}}
  {{- $projection := dict "global" $projectedGlobal -}}
  {{- $scheduling := dig "platform" "scheduling" dict $global -}}
  {{- $nodeSelector := default dict (index $scheduling "nodeSelector") -}}
  {{- $tolerations := default (list) (index $scheduling "tolerations") -}}
  {{- if eq $adapter "telemetry-agent" -}}
    {{- $telemetry := dig "platform" "telemetry" dict $global -}}
    {{- $telemetryProjection := dict -}}
    {{- range $key := list "endpoint" "apiKeySecretName" "caSecretName" -}}
      {{- if hasKey $telemetry $key -}}
        {{- $_ := set $telemetryProjection $key (deepCopy (index $telemetry $key)) -}}
      {{- end -}}
    {{- end -}}
    {{- if $telemetryProjection -}}
      {{- $_ := set $projectedGlobal "platform" (dict "telemetry" $telemetryProjection) -}}
    {{- end -}}
    {{- $_ := set $projection "cluster" (dict "nodeSelector" (deepCopy $nodeSelector) "tolerations" (deepCopy $tolerations)) -}}
  {{- else if eq $adapter "telemetry-agent-standalone" -}}
    {{- $_ := set $projection "gateway" (dict "nodeSelector" (deepCopy $nodeSelector) "tolerations" (deepCopy $tolerations)) -}}
  {{- else if eq $adapter "applications" -}}
    {{- $platform := dig "platform" dict $global -}}
    {{- $_ := set $projectedGlobal "platform" (dict
      "security" (deepCopy (default dict (index $platform "security")))
      "scheduling" (deepCopy $scheduling)) -}}
  {{- end -}}
  {{- $values = mustMergeOverwrite (deepCopy $projection) (deepCopy $appValues) -}}
  {{- $schedulingPath := "" -}}
  {{- if eq $adapter "telemetry-agent" -}}
    {{- $schedulingPath = "cluster" -}}
  {{- else if eq $adapter "telemetry-agent-standalone" -}}
    {{- $schedulingPath = "gateway" -}}
  {{- end -}}
  {{- if $schedulingPath -}}
    {{- $explicitComponent := default dict (index $appValues $schedulingPath) -}}
    {{- $resolvedComponent := default dict (index $values $schedulingPath) -}}
    {{- if kindIs "map" $explicitComponent -}}
      {{- range $key := list "nodeSelector" "tolerations" -}}
        {{- if hasKey $explicitComponent $key -}}
          {{- $value := index $explicitComponent $key -}}
          {{- if or (eq $key "tolerations") (and (eq $key "nodeSelector") (empty $value)) -}}
            {{- $_ := set $resolvedComponent $key (deepCopy $value) -}}
          {{- end -}}
        {{- end -}}
      {{- end -}}
      {{- $_ := set $values $schedulingPath $resolvedComponent -}}
    {{- end -}}
  {{- end -}}
  {{- /* The operator chart historically shared top-level nodeSelector with both collectors. */ -}}
  {{- if and (eq $adapter "telemetry-agent") (kindIs "map" $appValues) (hasKey $appValues "nodeSelector") -}}
    {{- $explicitCluster := default dict (index $appValues "cluster") -}}
    {{- if not (and (kindIs "map" $explicitCluster) (hasKey $explicitCluster "nodeSelector")) -}}
      {{- $legacySelector := index $appValues "nodeSelector" -}}
      {{- if kindIs "map" $legacySelector -}}
        {{- $resolvedCluster := default dict (index $values "cluster") -}}
        {{- $currentSelector := default dict (index $resolvedCluster "nodeSelector") -}}
        {{- $mergedSelector := mustMergeOverwrite (deepCopy $currentSelector) (deepCopy $legacySelector) -}}
        {{- if empty $legacySelector -}}
          {{- $mergedSelector = deepCopy $legacySelector -}}
        {{- end -}}
        {{- $_ := set $resolvedCluster "nodeSelector" $mergedSelector -}}
        {{- $_ := set $values "cluster" $resolvedCluster -}}
      {{- end -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- toYaml (dict "global" $global "values" $values) -}}
{{- end -}}
