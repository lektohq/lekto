{{- define "lekto.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "lekto.fullname" -}}
{{- $name := include "lekto.name" . -}}
{{- $full := .Release.Name -}}
{{- if not (contains $name $full) -}}
{{- $full = printf "%s-%s" $full $name -}}
{{- end -}}
{{- default $full .Values.fullnameOverride | trunc 50 | trimSuffix "-" -}}
{{- end -}}

{{- define "lekto.labels" -}}
app.kubernetes.io/name: {{ include "lekto.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "lekto.authSecret" -}}
{{- default (include "lekto.fullname" .) .Values.auth.existingSecret -}}
{{- end -}}

{{- define "lekto.meiliSecret" -}}
{{- default (include "lekto.authSecret" .) .Values.meilisearch.existingSecret -}}
{{- end -}}

{{- define "lekto.image" -}}
{{- $repository := .repository -}}
{{- with .registry -}}
{{- $repository = printf "%s/%s" (trimSuffix "/" .) $repository -}}
{{- end -}}
{{- printf "%s:%s" $repository .tag -}}
{{- end -}}

{{- define "lekto.modelEnv" -}}
{{- $common := dict "baseURL" "BASE_URL" "model" "MODEL" "timeout" "TIMEOUT" -}}
{{- $models := dict
    "LLM" (dict "config" .ai.llm "fields" (dict
      "temperature" "TEMPERATURE" "seed" "SEED" "responseFormat" "RESPONSE_FORMAT"
      "maxText" "MAX_TEXT" "maxTags" "MAX_TAGS" "pageImages" "PAGE_IMAGES"))
    "EMBEDDING" (dict "config" .ai.embeddings "fields" (dict
      "dimensions" "DIMENSIONS" "queryPrefix" "QUERY_PREFIX" "documentPrefix" "DOCUMENT_PREFIX"))
    "VISION" (dict "config" .ai.vision "fields" (dict "read" "READ")) -}}
{{- $env := .env -}}
{{- range $prefix, $model := $models -}}
  {{- range $field, $suffix := merge (dict) $common $model.fields -}}
    {{- $value := index $model.config $field -}}
    {{- if ne $value nil -}}
      {{- $_ := set $env (printf "LEKTO_%s_%s" $prefix $suffix) $value -}}
    {{- end -}}
  {{- end -}}
  {{- with $model.config.apiKeySecretRef -}}
    {{- $keyName := printf "LEKTO_%s_API_KEY" $prefix -}}
    {{- $name := required (printf "%s Secret reference requires a name" $keyName) .name -}}
    {{- $key := required (printf "%s Secret reference requires a key" $keyName) .key -}}
    {{- $_ := set $env $keyName (dict "secretKeyRef" (dict "name" $name "key" $key)) -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{- define "lekto.claimSpec" -}}
accessModes:
  - {{ .accessMode }}
{{- if .storageClass }}
storageClassName: {{ .storageClass | quote }}
{{- end }}
resources:
  requests:
    storage: {{ .size | quote }}
{{- end -}}
