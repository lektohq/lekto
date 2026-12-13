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
