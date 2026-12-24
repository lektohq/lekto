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

{{- /* A whole number from a values file is a float64: written plainly, not as 1e+06. */ -}}
{{- define "lekto.envValue" -}}
{{- if and (kindIs "float64" .) (eq . (float64 (int64 .))) -}}
{{- int64 . -}}
{{- else -}}
{{- toString . -}}
{{- end -}}
{{- end -}}

{{- define "lekto.image" -}}
{{- $repository := .repository -}}
{{- with .registry -}}
{{- $repository = printf "%s/%s" (trimSuffix "/" .) $repository -}}
{{- end -}}
{{- printf "%s:%s" $repository .tag -}}
{{- end -}}

{{- define "lekto.settingsEnv" -}}
{{- $values := .values -}}
{{- $env := .env -}}
{{- /* Leave image defaults to Lekto so envFrom and mounted config retain their precedence. */ -}}
{{- $settings := dict
    "PUID" (list $values.runtime.userId 1000)
    "PGID" (list $values.runtime.groupId 1000)
    "LEKTO_CONFIG_FILE" (list $values.runtime.configFile "")
    "S6_SERVICES_GRACETIME" (list $values.runtime.s6.servicesGraceTime 40000)
    "S6_KILL_GRACETIME" (list $values.runtime.s6.killGraceTime 1000)
    "S6_BEHAVIOUR_IF_STAGE2_FAILS" (list $values.runtime.s6.behaviourIfStage2Fails 2)
    "LEKTO_LOG_FORMAT" (list $values.logging.format "json")
    "LEKTO_LOG_LEVEL" (list $values.logging.level "INFO")
    "LEKTO_DB_TYPE" (list $values.database.type "sqlite")
    "LEKTO_DB_SQLITE_PATH" (list $values.database.sqlitePath "/data/lekto.db")
    "LEKTO_DB_HOST" (list $values.database.host "")
    "LEKTO_DB_PORT" (list $values.database.port 5432)
    "LEKTO_DB_NAME" (list $values.database.name "")
    "LEKTO_DB_USER" (list $values.database.user "")
    "LEKTO_DB_PASSWORD_FILE" (list $values.database.passwordFile "")
    "LEKTO_DB_SSL_MODE" (list $values.database.sslMode "")
    "LEKTO_DB_SSL_ROOT_CERT" (list $values.database.sslRootCert "")
    "LEKTO_STORAGE_TYPE" (list $values.objectStorage.type "filesystem")
    "LEKTO_STORAGE_PATH" (list $values.objectStorage.path "/data/objects")
    "LEKTO_STORAGE_S3_ENDPOINT_URL" (list $values.objectStorage.s3.endpointURL "")
    "LEKTO_STORAGE_S3_REGION" (list $values.objectStorage.s3.region "us-east-1")
    "LEKTO_STORAGE_S3_BUCKET" (list $values.objectStorage.s3.bucket "")
    "LEKTO_STORAGE_S3_ACCESS_KEY_ID_FILE" (list $values.objectStorage.s3.accessKeyIdFile "")
    "LEKTO_STORAGE_S3_SECRET_ACCESS_KEY_FILE" (list $values.objectStorage.s3.secretAccessKeyFile "")
    "LEKTO_STORAGE_S3_PATH_STYLE" (list $values.objectStorage.s3.pathStyle true)
    "LEKTO_API_MAX_UPLOAD_SIZE" (list $values.api.maxUploadSize "100MiB")
    "LEKTO_API_MAX_REQUEST_SIZE" (list $values.api.maxRequestSize "1MiB")
    "LEKTO_UI_DIR" (list $values.ui.directory "/opt/lekto/ui")
    "LEKTO_UI_SHORTCUT_URL" (list $values.ui.shortcutURL "")
    "LEKTO_SESSION_IDLE_TIMEOUT" (list $values.sessions.idleTimeout "P1D")
    "LEKTO_SESSION_MAX_AGE" (list $values.sessions.maxAge "P30D")
    "LEKTO_MCP_ENABLED" (list $values.mcp.enabled true)
    "LEKTO_API_MAX_TEXT" (list $values.mcp.maxDocumentText 20000)
    "LEKTO_WEBHOOK_MAX_PER_USER" (list $values.webhooks.maxPerUser 20)
    "LEKTO_WEBHOOK_SECRET_GRACE" (list $values.webhooks.secretGrace "P1D")
    "LEKTO_WEBHOOK_TIMEOUT" (list $values.webhooks.timeout 10)
    "LEKTO_WEBHOOK_MAX_ATTEMPTS" (list $values.webhooks.maxAttempts 10)
    "LEKTO_WEBHOOK_RETRY_DELAY" (list $values.webhooks.retryDelay 30)
    "LEKTO_WEBHOOK_DISABLE_AFTER" (list $values.webhooks.disableAfter 20)
    "LEKTO_WEBHOOK_CONCURRENCY" (list $values.webhooks.concurrency 4)
    "LEKTO_WEBHOOK_PRIVATE_TARGETS" (list $values.webhooks.privateTargets "admins")
    "LEKTO_WORKER_CONCURRENCY" (list $values.worker.concurrency 2)
    "LEKTO_WORKER_POLL_INTERVAL" (list $values.worker.pollInterval 1)
    "LEKTO_WORKER_SHUTDOWN_TIMEOUT" (list $values.worker.shutdownTimeout 30)
    "LEKTO_WORKER_MAX_CHILD_MEMORY" (list $values.worker.maxChildMemory "2GiB")
    "LEKTO_PIPELINE_MAX_ATTEMPTS" (list $values.pipeline.maxAttempts 3)
    "LEKTO_PIPELINE_RETRY_DELAY" (list $values.pipeline.retryDelay 30)
    "LEKTO_EVENT_POLL_INTERVAL" (list $values.events.pollInterval 1)
    "LEKTO_EVENT_MAX_ATTEMPTS" (list $values.events.maxAttempts 10)
    "LEKTO_CLEANUP_INTERVAL" (list $values.cleanup.interval 3600)
    "LEKTO_CLEANUP_RETENTION" (list $values.cleanup.retention "P7D")
    "LEKTO_TRASH_DAYS" (list $values.trash.days 30)
    "LEKTO_OCR_LANGUAGES" (list $values.ocr.languages "deu+eng")
    "LEKTO_OCR_TIMEOUT" (list $values.ocr.timeout 600)
    "LEKTO_OCR_POOR_READING_THRESHOLD" (list $values.ocr.poorReadingThreshold 0.08)
    "LEKTO_PDF_SEPARATOR_CODES" (list $values.pdf.separatorCodes "PATCHT")
    "LEKTO_PDF_TIMEOUT" (list $values.pdf.timeout 600)
    "LEKTO_MAIL_RENDER_TIMEOUT" (list $values.mail.renderTimeout 120)
    "LEKTO_MAIL_TIMEOUT" (list $values.mail.timeout 30)
    "LEKTO_MEILISEARCH_INDEX" (list $values.meilisearch.index "lekto-documents")
    "LEKTO_MEILISEARCH_TIMEOUT" (list $values.meilisearch.timeout 30)
    "LEKTO_MEILISEARCH_TASK_TIMEOUT" (list $values.meilisearch.taskTimeout 120)
    "LEKTO_SEARCH_LOCALES" (list $values.search.locales "deu+eng")
    "LEKTO_SEARCH_SEMANTIC_RATIO" (list $values.search.semanticRatio 0.5)
    "LEKTO_SEARCH_EMBED_TIMEOUT" (list $values.search.embedTimeout 5)
    "LEKTO_SEARCH_MIN_MEANING_SCORE" (list $values.search.minMeaningScore "")
    "LEKTO_SEARCH_MAX_TEXT" (list $values.search.maxText 200000)
    "LEKTO_SEARCH_CHUNK_SIZE" (list $values.search.chunkSize 1500)
    "LEKTO_SEARCH_MAX_CHUNKS" (list $values.search.maxChunks 8)
    "LEKTO_SEARCH_RECONCILE_INTERVAL" (list $values.search.reconcileInterval 21600)
    "LEKTO_SEARCH_REBUILD_TIMEOUT" (list $values.search.rebuildTimeout 21600)
    "LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD" (list $values.contacts.matchThreshold 0.9)
    "LEKTO_MASTER_DATA_CONTACT_SUGGEST_THRESHOLD" (list $values.contacts.suggestThreshold 0.75)
    "LEKTO_MASTER_DATA_CONTACT_FREE_MAIL_DOMAINS" (list $values.contacts.freeMailDomains "")
    "LEKTO_MASTER_DATA_CONTACT_LOGO_FETCH_ENABLED" (list $values.contacts.fetchLogos false)
    "LEKTO_CLASSIFIER_TYPE" (list $values.classifier.type "scikit-learn")
    "LEKTO_CLASSIFIER_MIN_EXAMPLES" (list $values.classifier.minExamples 20)
    "LEKTO_CLASSIFIER_RETRAIN_AFTER" (list $values.classifier.retrainAfter 25)
    "LEKTO_CLASSIFIER_CONTACT_THRESHOLD" (list $values.classifier.contactThreshold 0.65)
    "LEKTO_CLASSIFIER_DOCUMENT_TYPE_THRESHOLD" (list $values.classifier.documentTypeThreshold 0.65)
    "LEKTO_CLASSIFIER_TOPIC_THRESHOLD" (list $values.classifier.topicThreshold 0.65)
    "LEKTO_CLASSIFIER_SPACE_THRESHOLD" (list $values.classifier.spaceThreshold 0.8)
    "LEKTO_CLASSIFIER_TAG_THRESHOLD" (list $values.classifier.tagThreshold 0.8)
    "LEKTO_NEIGHBOURS_COUNT" (list $values.neighbours.count 5)
    "LEKTO_NEIGHBOURS_MIN_SIMILARITY" (list $values.neighbours.minSimilarity 0.85)
    "LEKTO_PUSH_VAPID_PRIVATE_KEY_FILE" (list $values.notifications.vapidPrivateKeyFile "")
    "LEKTO_PUSH_SUBJECT" (list $values.notifications.subject "")
    "LEKTO_UPDATE_CHECK_ENABLED" (list $values.updates.enabled true)
    "LEKTO_RULE_PATTERN_TIMEOUT" (list $values.rules.patternTimeout 0.2)
    "LEKTO_RULE_MAX_TEXT" (list $values.rules.maxText 200000)
    "LEKTO_RULE_MAX_APPLY_DOCUMENTS" (list $values.rules.maxApplyDocuments 1000)
    "LEKTO_LOCALE_CODE" (list $values.locale.code "de")
    "LEKTO_LOCALE_CURRENCY" (list $values.locale.currency "EUR")
-}}
{{- if $values.oidc.enabled -}}
  {{- $settings = merge $settings (dict
    "LEKTO_OIDC_SCOPES" (list $values.oidc.scopes "openid profile email")
    "LEKTO_OIDC_DISPLAY_NAME" (list $values.oidc.displayName "Single sign-on")
    "LEKTO_OIDC_AUTO_CREATE" (list $values.oidc.autoCreate false)
    "LEKTO_OIDC_USERNAME_CLAIM" (list $values.oidc.usernameClaim "preferred_username")
  ) -}}
{{- end -}}
{{- range $name, $setting := $settings -}}
  {{- $value := index $setting 0 -}}
  {{- $default := index $setting 1 -}}
  {{- if and (ne $value nil) (ne (toString $value) "") (ne (toString $value) (toString $default)) -}}
    {{- $_ := set $env $name $value -}}
  {{- end -}}
{{- end -}}
{{- $secrets := dict
    "LEKTO_DB_PASSWORD" $values.database.passwordSecretRef
    "LEKTO_STORAGE_S3_ACCESS_KEY_ID" $values.objectStorage.s3.accessKeyIdSecretRef
    "LEKTO_STORAGE_S3_SECRET_ACCESS_KEY" $values.objectStorage.s3.secretAccessKeySecretRef
    "LEKTO_PUSH_VAPID_PRIVATE_KEY" $values.notifications.vapidPrivateKeySecretRef
-}}
{{- range $name, $ref := $secrets -}}
  {{- with $ref -}}
    {{- include "lekto.addSecretEnv" (dict "env" $env "name" $name "ref" .) -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{- define "lekto.addSecretEnv" -}}
{{- $name := required (printf "%s Secret reference requires a name" .name) .ref.name -}}
{{- $key := required (printf "%s Secret reference requires a key" .name) .ref.key -}}
{{- if hasKey .env (printf "%s_FILE" .name) -}}
  {{- fail (printf "Configure either a Secret reference or a mounted file for %s" .name) -}}
{{- end -}}
{{- $_ := set .env .name (dict "secretKeyRef" (dict "name" $name "key" $key)) -}}
{{- end -}}

{{- define "lekto.modelEnv" -}}
{{- $common := dict "baseURL" "BASE_URL" "model" "MODEL" "timeout" "TIMEOUT" "apiKeyFile" "API_KEY_FILE" -}}
{{- $defaults := dict
    "LLM" (dict "type" "openai-compatible" "timeout" 300 "temperature" 0 "responseFormat" "json_schema" "maxText" 12000 "maxTags" 200 "pageImages" 0)
    "EMBEDDING" (dict "timeout" 60)
    "VISION" (dict "type" "openai-compatible" "timeout" 1800 "read" "request") -}}
{{- $models := dict
    "LLM" (dict "path" "ai.llm" "config" .ai.llm "fields" (dict
      "type" "TYPE" "temperature" "TEMPERATURE" "seed" "SEED" "responseFormat" "RESPONSE_FORMAT"
      "anthropicEffort" "ANTHROPIC_EFFORT"
      "maxText" "MAX_TEXT" "maxTags" "MAX_TAGS" "pageImages" "PAGE_IMAGES"))
    "EMBEDDING" (dict "path" "ai.embeddings" "config" .ai.embeddings "fields" (dict
      "dimensions" "DIMENSIONS" "queryPrefix" "QUERY_PREFIX" "documentPrefix" "DOCUMENT_PREFIX"))
    "VISION" (dict "path" "ai.vision" "config" .ai.vision "fields" (dict
      "type" "TYPE" "read" "READ" "anthropicEffort" "ANTHROPIC_EFFORT")) -}}
{{- $env := .env -}}
{{- range $prefix, $model := $models -}}
  {{- if not (kindIs "bool" $model.config.enable) -}}
    {{- fail (printf "%s.enable must be true or false" $model.path) -}}
  {{- end -}}
  {{- if not $model.config.enable -}}
    {{- continue -}}
  {{- end -}}
  {{- $_ := required (printf "Set %s.baseURL when this model is enabled" $model.path) $model.config.baseURL -}}
  {{- $_ := required (printf "Set %s.model when this model is enabled" $model.path) $model.config.model -}}
  {{- range $field, $suffix := merge (dict) $common $model.fields -}}
    {{- $value := index $model.config $field -}}
    {{- $default := index (index $defaults $prefix) $field -}}
    {{- if and (ne $value nil) (ne (toString $value) "") (ne (toString $value) (toString $default)) -}}
      {{- $_ := set $env (printf "LEKTO_%s_%s" $prefix $suffix) $value -}}
    {{- end -}}
  {{- end -}}
  {{- with $model.config.apiKeySecretRef -}}
    {{- $keyName := printf "LEKTO_%s_API_KEY" $prefix -}}
    {{- include "lekto.addSecretEnv" (dict "env" $env "name" $keyName "ref" .) -}}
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
