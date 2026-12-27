"""Why a check came out as it did, or a rule's action did not act: a code with parameters
(`.knowledge/architecture/reasons-with-codes.md`). Clients translate the code (the web UI with its
messages); the English text stays for the API, the processing log and the language model.

Every code has an English template (`TEMPLATES`) that names its parameters as `{name}`; a
parameter may name its kind after a colon (`KINDS`), which says how it is written: `{names:or}`
a list of names, quoted and joined by "or", `{date:date}` a day in ISO 8601, `{share:percent}`
a fraction as a percentage, `{value:value}` a field's value as a reason shows it (yes or no,
none, or the text). A parameter without a kind is text. `Reason.text` renders the template;
`catalog` lists the codes with their parameters and kinds for the clients (the OpenAPI
document).

A reason may be about a custom field (`subject`, its name: "'Amount': the amount does not
appear in the text"), come from a rule (`rule`, its name), or, among a node's reasons, be about
one of the built-in check fields (`field`: "contact: no contact recognised"). `TEXT` is a
reason as written: by a person (a review a rule forces, a migration plan's), or stored before
reasons had codes.

Why it is built so: `.knowledge/architecture/lekto-reasons-core-domain.md`.
"""

import json
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Self

from lekto.core.domain.errors import ValidationError
from lekto.core.domain.json_value import JsonObject, JsonValue, as_object, as_text


class ReasonCode(StrEnum):
    TEXT = "text"
    ERROR = "error"
    # contact, document type, topic (the judge)
    SIGNALS_DISAGREE = "signals_disagree"
    ONLY_SUGGESTED = "only_suggested"
    ONE_SIGNAL_ONLY = "one_signal_only"
    ONLY_IDENTIFIER = "only_identifier"
    CONTACT_IS_RECIPIENT = "contact_is_recipient"
    CONTACT_IDENTIFIERS_SEVERAL = "contact_identifiers_several"
    CONTACT_IDENTIFIER_OF_OTHER = "contact_identifier_of_other"
    CONTACT_NEW_PROPOSED = "contact_new_proposed"
    CONTACT_NONE = "contact_none"
    CONTACT_NONE_NO_MODEL = "contact_none_no_model"
    CONTACT_NOT_IN_TEXT = "contact_not_in_text"
    SENDER_NOT_A_CONTACT = "sender_not_a_contact"
    SENDER_MATCHES_SEVERAL = "sender_matches_several"
    SENDER_ONLY_SIMILAR = "sender_only_similar"
    TYPE_NEW_PROPOSED = "type_new_proposed"
    TYPE_NONE = "type_none"
    TOPIC_WITHOUT_CONTACT = "topic_without_contact"
    TOPIC_NONE = "topic_none"
    TOPIC_CONTACT_SUGGESTED = "topic_contact_suggested"
    # space (the judge)
    SPACE_CHOSEN_BY_PERSON = "space_chosen_by_person"
    SPACE_NAMED_UNSEEN = "space_named_unseen"
    SPACE_STAYS_FOR_NAMED = "space_stays_for_named"
    SPACE_SHOWS_MORE = "space_shows_more"
    SPACE_HAND_OVER = "space_hand_over"
    SPACE_UPLOADER_UNSEEN = "space_uploader_unseen"
    SPACE_OTHER = "space_other"
    SPACES_DISAGREE = "spaces_disagree"
    # dates, periods and field values (the judge and the fields node)
    DATE_NONE = "date_none"
    DATE_NONE_FROM_MODEL = "date_none_from_model"
    NOT_A_DATE = "not_a_date"
    DATE_IMPLAUSIBLE = "date_implausible"
    SAME_AS_DOCUMENT_DATE = "same_as_document_date"
    NOT_A_PERIOD = "not_a_period"
    PERIOD_IMPLAUSIBLE = "period_implausible"
    PERIOD_NO_YEAR = "period_no_year"
    PERIOD_IN_WORDS = "period_in_words"
    SAME_DAY_AS_DOCUMENT_DATE = "same_day_as_document_date"
    FIELD_SET_BY_HAND = "field_set_by_hand"
    FIELD_BY_HAND_MISSING = "field_by_hand_missing"
    FIELD_NOT_FOUND = "field_not_found"
    FIELD_NOT_READ_NO_MODEL = "field_not_read_no_model"
    VALUE_INVALID = "value_invalid"
    QUOTE_NOT_IN_TEXT = "quote_not_in_text"
    QUOTE_MISSING = "quote_missing"
    QUOTE_WITHOUT_VALUE = "quote_without_value"
    QUOTE_TOO_SHORT = "quote_too_short"
    DATE_NOT_IN_TEXT = "date_not_in_text"
    PERIOD_NOT_IN_TEXT = "period_not_in_text"
    AMOUNT_NOT_IN_TEXT = "amount_not_in_text"
    CURRENCY_NOT_IN_TEXT = "currency_not_in_text"
    NUMBER_NOT_IN_TEXT = "number_not_in_text"
    LINK_NOT_IN_TEXT = "link_not_in_text"
    TEXT_NOT_IN_TEXT = "text_not_in_text"
    VALUE_READ_UNSURE = "value_read_unsure"
    LABEL_APART = "label_apart"
    PAGE_POORLY_READ = "page_poorly_read"
    PAGE_POORLY_READ_CONTENT = "page_poorly_read_content"
    SURROUNDINGS_POORLY_READ = "surroundings_poorly_read"
    # metadata taken over from another system
    SOURCE_LACKS_CONTACT = "source_lacks_contact"
    SOURCE_LACKS_DOCUMENT_TYPE = "source_lacks_document_type"
    SOURCE_LACKS_DOCUMENT_DATE = "source_lacks_document_date"
    PAPERLESS_USER_REVIEW = "paperless_user_review"
    PAPERLESS_CORRESPONDENT_REVIEW = "paperless_correspondent_review"
    PAPERLESS_DOCUMENT_TYPE_REVIEW = "paperless_document_type_review"
    PAPERLESS_TAG_REVIEW = "paperless_tag_review"
    PAPERLESS_CUSTOM_FIELD_REVIEW = "paperless_custom_field_review"
    PAPERLESS_STORAGE_PATH_REVIEW = "paperless_storage_path_review"
    PAPERLESS_ASN_REVIEW = "paperless_asn_review"
    # rules
    FIELD_DOES_NOT_APPLY = "field_does_not_apply"
    FIELD_GONE = "field_gone"
    CONTACT_GONE = "contact_gone"
    DOCUMENT_TYPE_GONE = "document_type_gone"
    TOPIC_GONE = "topic_gone"
    TAG_GONE = "tag_gone"
    SPACE_GONE = "space_gone"
    TAG_IS_GROUP = "tag_is_group"
    RULE_OTHER_SPACE = "rule_other_space"
    SPACE_NO_RIGHT_ANY_MORE = "space_no_right_any_more"
    SPACE_NO_RIGHT = "space_no_right"
    SPACE_WIDENS_UNCONFIRMED = "space_widens_unconfirmed"
    SPACE_WIDENS_NEEDS_CONFIRMED = "space_widens_needs_confirmed"
    # No longer written since a review is asked outside processing too; older log entries keep it.
    REVIEW_ON_ARRIVAL_ONLY = "review_on_arrival_only"
    REVIEW_CONFIRMED = "review_confirmed"
    RULES_DISAGREE = "rules_disagree"
    VALUE_OTHER_NOT_ACCEPTED = "value_other_not_accepted"
    PERSON_DECIDED_FIELD = "person_decided_field"
    RULE_VALUE_ON_UNCONFIRMED = "rule_value_on_unconfirmed"
    MODEL_VALUE_OTHER = "model_value_other"
    RULES_VALUE_ON_UNCONFIRMED = "rules_value_on_unconfirmed"
    RULES_MODEL_VALUE_OTHER = "rules_model_value_other"
    TOPIC_PERSON_CHOSE = "topic_person_chose"
    TOPIC_NO_CONTACT = "topic_no_contact"
    TOPIC_NOT_ENABLED = "topic_not_enabled"
    TAG_ADDED_AND_REMOVED = "tag_added_and_removed"
    TAG_REMOVED_BY_PERSON = "tag_removed_by_person"
    TAG_SET_BY_PERSON = "tag_set_by_person"
    TAG_ABOVE_KEPT = "tag_above_kept"
    TITLE_EMPTY = "title_empty"
    TITLE_YIELDS = "title_yields"
    VALUE_EMPTY = "value_empty"
    TEMPLATE_MISSING_VALUE = "template_missing_value"
    TEMPLATE_UNREADABLE = "template_unreadable"
    # nodes: failures, notes, abstaining signals
    NODE_ATTEMPTS_EXHAUSTED = "node_attempts_exhausted"
    NODE_CRASHED = "node_crashed"
    FILE_NOT_PDF_OR_IMAGE = "file_not_pdf_or_image"
    FILE_DAMAGED = "file_damaged"
    FILE_NOT_PROCESSABLE = "file_not_processable"
    PDF_ENCRYPTED = "pdf_encrypted"
    PDF_UNREADABLE = "pdf_unreadable"
    PDF_UNREADABLE_DETAIL = "pdf_unreadable_detail"
    PDF_TOO_COMPLEX = "pdf_too_complex"
    MAIL_TOO_COMPLEX = "mail_too_complex"
    IMAGE_UNREADABLE = "image_unreadable"
    IMAGE_UNREADABLE_DETAIL = "image_unreadable_detail"
    IMAGE_TOO_LARGE = "image_too_large"
    DOCUMENT_NO_PAGES = "document_no_pages"
    DOCUMENT_TOO_MANY_PAGES = "document_too_many_pages"
    EDIT_TOO_MANY_PAGES = "edit_too_many_pages"
    PREVIEW_TOO_MANY_PAGES = "preview_too_many_pages"
    OCR_FAILED = "ocr_failed"
    TEXT_UNREADABLE = "text_unreadable"
    GLYPHS_REPAIRED = "glyphs_repaired"
    GLYPHS_UNREPAIRED = "glyphs_unrepaired"
    SIGNATURE_DROPPED = "signature_dropped"
    COLOURS_CONVERTED = "colours_converted"
    NOT_PDFA = "not_pdfa"
    ARCHIVE_NOT_PDFA = "archive_not_pdfa"
    VISION_READ = "vision_read"
    VISION_READ_PRIMARY = "vision_read_primary"
    VISION_READ_NO_TEXT = "vision_read_no_text"
    VISION_READ_POOR = "vision_read_poor"
    VISION_FAILED = "vision_failed"
    VISION_DISPUTED = "vision_disputed"
    VISION_OMITTED = "vision_omitted"
    VISION_NOT_CONFIGURED = "vision_not_configured"
    NO_TEXT = "no_text"
    ONLY_SEPARATOR_SHEETS = "only_separator_sheets"
    ANSWER_UNFIT = "answer_unfit"
    PAGE_IMAGES_REFUSED = "page_images_refused"
    NOTHING_RECOGNISED = "nothing_recognised"
    MASTER_DATA_CHANGED = "master_data_changed"
    METADATA_UNFIT = "metadata_unfit"
    TAKEN_OVER = "taken_over"
    SPACE_CHANGED_MEANWHILE = "space_changed_meanwhile"
    RULES_BACK_AND_FORTH = "rules_back_and_forth"
    RULES_CHANGE_UNFIT = "rules_change_unfit"
    SIGNAL_DID_NOT_RUN = "signal_did_not_run"
    NO_LANGUAGE_MODEL = "no_language_model"
    NO_DOCUMENT_TEXT = "no_document_text"
    NO_CLASSIFIER = "no_classifier"
    CLASSIFIER_UNUSABLE = "classifier_unusable"
    CLASSIFIER_UNTRAINED = "classifier_untrained"
    NEIGHBOURS_OFF = "neighbours_off"
    NO_EMBEDDING_INDEX = "no_embedding_index"
    TEXT_NOT_EMBEDDED = "text_not_embedded"
    VECTOR_MISFIT = "vector_misfit"
    NO_UPLOADER = "no_uploader"
    INDEX_UNAVAILABLE = "index_unavailable"
    NO_SIMILAR = "no_similar"
    # problems: requests the API refuses
    INPUT_MISSING = "input_missing"
    INPUT_TOO_SHORT = "input_too_short"
    INPUT_TOO_LONG = "input_too_long"
    INPUT_TOO_FEW = "input_too_few"
    INPUT_TOO_MANY = "input_too_many"
    INPUT_TOO_SMALL = "input_too_small"
    INPUT_ABOVE = "input_above"
    INPUT_TOO_LARGE = "input_too_large"
    INPUT_BELOW = "input_below"
    INPUT_CHOICE = "input_choice"
    INPUT_NOT_ID = "input_not_id"
    INPUT_NOT_DATE = "input_not_date"
    INPUT_NOT_DATETIME = "input_not_datetime"
    INPUT_NOT_NUMBER = "input_not_number"
    INPUT_NOT_INTEGER = "input_not_integer"
    INPUT_NOT_BOOLEAN = "input_not_boolean"
    INPUT_NOT_TEXT = "input_not_text"
    INPUT_NOT_LIST = "input_not_list"
    INPUT_NOT_OBJECT = "input_not_object"
    INPUT_UNKNOWN = "input_unknown"
    INPUT_PATTERN = "input_pattern"
    INPUT_INVALID = "input_invalid"
    CURSOR_INVALID = "cursor_invalid"
    BODY_TOO_LARGE = "body_too_large"
    UPLOAD_TOO_LARGE = "upload_too_large"
    FILE_EMPTY = "file_empty"
    FILE_TYPE_UNSUPPORTED = "file_type_unsupported"
    MAIL_PAGES_NOT_EDITABLE = "mail_pages_not_editable"
    MAIL_FILE_NOT_REPLACEABLE = "mail_file_not_replaceable"
    PAGES_CHANGED_MEANWHILE = "pages_changed_meanwhile"
    SIGN_IN_AS_JSON = "sign_in_as_json"
    WEBHOOK_TESTS_TOO_MANY = "webhook_tests_too_many"
    IN_USE = "in_use"
    NAME_TAKEN = "name_taken"
    TOPIC_CARRIED = "topic_carried"
    CONTACT_CHANGED_MEANWHILE = "contact_changed_meanwhile"
    CHOICES_IN_USE = "choices_in_use"
    VALUES_OUTSIDE_SCOPE = "values_outside_scope"
    TITLE_PATTERN_USES_FIELD = "title_pattern_uses_field"
    TYPE_HAS_VALUES = "type_has_values"
    TAG_HAS_CHILDREN = "tag_has_children"
    TAG_HAS_CONTACTS = "tag_has_contacts"
    TAG_HAS_TYPES = "tag_has_types"
    TOPIC_ENABLED_BY = "topic_enabled_by"
    TAG_USED_BY_RULES = "tag_used_by_rules"
    FIELD_USED_BY_PATTERNS = "field_used_by_patterns"
    FIELD_USED_BY_RULES = "field_used_by_rules"
    FIELD_USED_BY_RETENTION = "field_used_by_retention"
    FIELD_USED_BY_WEBHOOKS = "field_used_by_webhooks"
    FIELD_USED_BY_TEMPLATE_FIELDS = "field_used_by_template_fields"
    TYPE_USED_BY_TEMPLATE_FIELDS = "type_used_by_template_fields"
    FIELD_KEY_TAKEN = "field_key_taken"
    IDENTIFIER_OF_PERSON = "identifier_of_person"
    IDENTIFIER_OF_CONTACT = "identifier_of_contact"
    PROFILE_IDENTIFIER_OF_CONTACT = "profile_identifier_of_contact"
    NAME_OF_CONTACT = "name_of_contact"
    NAME_TOO_CLOSE = "name_too_close"
    LOGO_UPLOADED = "logo_uploaded"
    LOGO_TYPE = "logo_type"
    LOGO_UPLOAD_TYPE = "logo_upload_type"
    TRAINING_NEEDS_EXAMPLES = "training_needs_examples"
    JOB_NOT_FAILED = "job_not_failed"
    JOB_ALREADY_QUEUED = "job_already_queued"
    JOB_RETRY_IN_DOCUMENT = "job_retry_in_document"
    RULE_FOLLOWS_TYPE = "rule_follows_type"
    PERSONAL_SPACE_UNDELETABLE = "personal_space_undeletable"
    SPACE_NOT_EMPTY = "space_not_empty"
    SPACE_HAS_TRASH = "space_has_trash"
    SPACE_NAME_TAKEN = "space_name_taken"
    NO_WRITE_ACCESS_TO_SPACE = "no_write_access_to_space"
    USERNAME_TAKEN = "username_taken"
    LAST_ADMIN = "last_admin"
    USER_DELETION_BLOCKED = "user_deletion_blocked"
    USER_DELETED = "user_deleted"
    USER_NOT_DELETED = "user_not_deleted"
    DISPLAY_NAME_TAKEN = "display_name_taken"
    USERNAME_OF_OTHER = "username_of_other"
    LENSES_LIMIT = "lenses_limit"
    LENS_CONDITION_CYCLE = "lens_condition_cycle"
    LENS_CONDITION_DEPTH = "lens_condition_depth"
    LENS_CONDITION_WORDS = "lens_condition_words"
    LENS_CONDITION_BREAKS = "lens_condition_breaks"
    CONDITIONS_LIMIT = "conditions_limit"
    CONDITIONS_TOO_LONG = "conditions_too_long"
    RULES_LIMIT = "rules_limit"
    WEBHOOKS_LIMIT = "webhooks_limit"
    MODEL_CALL_TAKEN = "model_call_taken"
    MODEL_CALL_ADMINS = "model_call_admins"
    MODEL_CALL_WITHOUT_PUBLIC_URL = "model_call_without_public_url"
    OPEN_FIELDS = "open_fields"
    DUPLICATE_OF = "duplicate_of"
    NEW_VERSION = "new_version"
    NEW_VERSION_DIFFERS = "new_version_differs"
    DUPLICATE_OF_VERSION = "duplicate_of_version"
    DUPLICATE_UNSEEN = "duplicate_unseen"
    FILE_IN_TRASH = "file_in_trash"
    FILE_IN_TRASH_UNSEEN = "file_in_trash_unseen"
    IN_TRASH = "in_trash"
    RESUBMISSION_IN_PAST = "resubmission_in_past"
    RESUBMISSION_NOT_DUE = "resubmission_not_due"
    RESUBMISSION_BY_PERSON = "resubmission_by_person"
    RESUBMISSION_WITHOUT_BASE = "resubmission_without_base"
    NOT_IN_TRASH = "not_in_trash"
    MERGED_INTO_TRASHED = "merged_into_trashed"
    MERGED_INTO_TRASHED_UNSEEN = "merged_into_trashed_unseen"
    MERGED_INTO_UNEDITABLE = "merged_into_uneditable"
    MERGED_INTO_UNEDITABLE_UNSEEN = "merged_into_uneditable_unseen"
    NO_TRASHED_TWIN = "no_trashed_twin"
    NO_TEXT_YET = "no_text_yet"
    NO_STRUCTURE_YET = "no_structure_yet"
    BEING_PROCESSED = "being_processed"
    ONLY_FAILED_RETRIED = "only_failed_retried"
    RECEIVE_NOT_REPEATABLE = "receive_not_repeatable"
    SEPARATE_NOT_REPEATABLE = "separate_not_repeatable"
    NOT_WAITING_FOR_CONFIRMATION = "not_waiting_for_confirmation"
    STILL_RUNNING = "still_running"
    NO_TEXT_TO_EXTRACT = "no_text_to_extract"
    NO_VISION_MODEL = "no_vision_model"
    CANNOT_SKIP = "cannot_skip"
    UNCERTAIN_BEFORE_FILING = "uncertain_before_filing"
    INVALID_CREDENTIALS = "invalid_credentials"
    INVALID_ONE_TIME_CODE = "invalid_one_time_code"
    SECOND_FACTOR_REQUIRED = "second_factor_required"
    ACCOUNT_INACTIVE = "account_inactive"
    AUTHENTICATION_REQUIRED = "authentication_required"
    SESSION_EXPIRED = "session_expired"
    TOKEN_INVALID = "token_invalid"
    WRONG_PASSWORD = "wrong_password"
    TOTP_ALREADY_ON = "totp_already_on"
    TOTP_NEEDS_PASSWORD = "totp_needs_password"
    NO_TOTP_SETUP = "no_totp_setup"
    TOTP_OFF = "totp_off"
    CODE_INVALID = "code_invalid"
    TOTP_SECRET_UNREADABLE = "totp_secret_unreadable"
    READ_ONLY_TOKEN = "read_only_token"
    UPLOAD_ONLY_TOKEN = "upload_only_token"
    UPLOAD_ONLY_TOKEN_FIELDS = "upload_only_token_fields"
    TOKEN_LACKS_RIGHT = "token_lacks_right"
    TOKEN_RIGHTS_EMPTY = "token_rights_empty"
    TOKEN_ADMIN_RIGHTS = "token_admin_rights"
    TOKEN_RIGHT_NOT_HELD = "token_right_not_held"
    RIGHT_MISSING = "right_missing"
    ROLE_RIGHT_INVALID = "role_right_invalid"
    ROLES_FROM_PROVIDER = "roles_from_provider"
    PROPOSAL_DECIDED = "proposal_decided"
    PROPOSAL_OF_OTHER_KIND = "proposal_of_other_kind"
    PUSH_OFF = "push_off"
    PUSH_ENDPOINT_REFUSED = "push_endpoint_refused"
    PUSH_KEYS_INVALID = "push_keys_invalid"
    PUSH_DEVICES_LIMIT = "push_devices_limit"
    CSRF_MISSING = "csrf_missing"
    SESSION_NEEDED = "session_needed"
    OIDC_MISMATCH = "oidc_mismatch"
    OIDC_RELINK = "oidc_relink"
    OIDC_LINKED_ELSEWHERE = "oidc_linked_elsewhere"
    OIDC_NO_ACCOUNT = "oidc_no_account"
    OIDC_PASSWORD_FIRST = "oidc_password_first"
    # the rest of the problems, rules disabled and skipped
    NOT_FOUND = "not_found"
    PAGE_NOT_FOUND = "page_not_found"
    VERSION_NOT_FOUND = "version_not_found"
    FILE_NOT_FOUND = "file_not_found"
    RULE_VERSION_NOT_FOUND = "rule_version_not_found"
    NAME_EMPTY = "name_empty"
    NAME_TOO_LONG = "name_too_long"
    ADMINS_ONLY = "admins_only"
    EDITORS_ONLY = "editors_only"
    ADMINS_CANNOT = "admins_cannot"
    NO_WRITE_ACCESS_TO_DOCUMENT = "no_write_access_to_document"
    SESSION_NEEDED_CREATE_USER = "session_needed_create_user"
    SESSION_NEEDED_ROLE = "session_needed_role"
    SESSION_NEEDED_PROFILE = "session_needed_profile"
    PROFILE_OWN_ONLY = "profile_own_only"
    PERSONAL_SPACE_DESCRIBE = "personal_space_describe"
    SPACE_MANAGE = "space_manage"
    SPACE_MEMBERS_PERSONAL = "space_members_personal"
    SPACE_MEMBERS = "space_members"
    SPACE_RULE_APPLY = "space_rule_apply"
    RULE_APPLY_TOO_MANY = "rule_apply_too_many"
    RULE_DISABLED_DELETED = "rule_disabled_deleted"
    RULE_DISABLED_PERSONAL_SPACE = "rule_disabled_personal_space"
    RULE_DISABLED_CHOICE = "rule_disabled_choice"
    RULE_WEBHOOK_GONE = "rule_webhook_gone"
    RULE_FACT_KIND_GONE = "rule_fact_kind_gone"
    RULE_FACT_ROLE_GONE = "rule_fact_role_gone"
    RULE_TEMPLATE_FACT_KIND_GONE = "rule_template_fact_kind_gone"
    RULE_CONDITIONS_DROPPED = "rule_conditions_dropped"
    RULE_WEBHOOK_UNREADABLE = "rule_webhook_unreadable"
    TASK_NO_ANSWER = "task_no_answer"
    TASK_ERROR = "task_error"
    TASK_INVALID = "task_invalid"
    TASK_TOO_LARGE = "task_too_large"
    TASK_UNDELIVERED = "task_undelivered"
    TASK_RUN_OVER = "task_run_over"
    TASK_RUN_STOPPED = "task_run_stopped"
    RULE_ASKS_ON_ARRIVAL = "rule_asks_on_arrival"
    RULE_ASKS_WITHOUT_PUBLIC_URL = "rule_asks_without_public_url"
    RULE_NOTIFIES_NON_MEMBER = "rule_notifies_non_member"
    TASK_NO_PUBLIC_URL = "task_no_public_url"
    TASK_TOKEN_INVALID = "task_token_invalid"
    TASK_LINK_INVALID = "task_link_invalid"
    TASK_OVER = "task_over"
    SKIP_CHANGED_MEANWHILE = "skip_changed_meanwhile"
    SKIP_NOT_AVAILABLE = "skip_not_available"
    BULK_TOO_MANY = "bulk_too_many"
    BULK_SEARCH_TOO_WIDE = "bulk_search_too_wide"
    BULK_IDS_AND_FILTER = "bulk_ids_and_filter"
    # presets: setup shared as YAML
    PRESET_YAML_UNREADABLE = "preset_yaml_unreadable"
    PRESET_TOO_LARGE = "preset_too_large"
    PRESET_TOO_MANY = "preset_too_many"
    PRESET_SECTION_UNKNOWN = "preset_section_unknown"
    PRESET_NAME_MISSING = "preset_name_missing"
    PRESET_DUPLICATE = "preset_duplicate"
    PRESET_SETTING_UNKNOWN = "preset_setting_unknown"
    PRESET_SETTING_UNREADABLE = "preset_setting_unreadable"
    PRESET_UNREADABLE = "preset_unreadable"
    PRESET_UNASSIGNED = "preset_unassigned"
    PRESET_WEBHOOK_URL_MISSING = "preset_webhook_url_missing"
    PRESET_REFUSED = "preset_refused"
    PRESET_SOURCE_OFF = "preset_source_off"
    PRESET_SOURCE_UNREACHABLE = "preset_source_unreachable"
    PRESET_NOT_FOUND = "preset_not_found"
    # value checks a person meets in the UI
    NOT_IBAN = "not_iban"
    NOT_CUSTOMER_NUMBER = "not_customer_number"
    NOT_OF_KIND = "not_of_kind"
    FACT_KIND_UNKNOWN = "fact_kind_unknown"
    FACT_NOT_IN_TEXT = "fact_not_in_text"
    FACT_NOT_ASKED = "fact_not_asked"
    HOLDER_NOT_LISTED = "holder_not_listed"
    HOLDER_KIND_UNKNOWN = "holder_kind_unknown"
    HOLDER_NAME_NOT_NEAR = "holder_name_not_near"
    FACT_CRITERION_EMPTY = "fact_criterion_empty"
    REF_UNKNOWN = "ref_unknown"
    RULE_FACT_OF_PERSON = "rule_fact_of_person"
    RELATION_EXISTS = "relation_exists"
    RELATION_NOT_FOUND = "relation_not_found"
    RELATION_TO_ITSELF = "relation_to_itself"
    FACT_FILTER_OF_PERSON = "fact_filter_of_person"
    FACT_OF_A_PERSON = "fact_of_a_person"
    FACT_NOT_FOUND = "fact_not_found"
    FACT_EXISTS = "fact_exists"
    FACT_OF_PERSON = "fact_of_person"
    FACT_NOT_AT_CONTACT = "fact_not_at_contact"
    NOT_PERSONNEL_NUMBER = "not_personnel_number"
    NOT_DOMAIN = "not_domain"
    FREE_MAIL_DOMAIN = "free_mail_domain"
    NOT_TAX_ID = "not_tax_id"
    NOT_SOCIAL_SECURITY_NUMBER = "not_social_security_number"
    NOT_HEALTH_INSURANCE_NUMBER = "not_health_insurance_number"
    NOT_EMAIL_ADDRESS = "not_email_address"
    BIRTH_DATE_TOO_EARLY = "birth_date_too_early"
    BIRTH_DATE_IN_FUTURE = "birth_date_in_future"
    PERSON_TOO_MANY_ALIASES = "person_too_many_aliases"
    PERSON_TOO_MANY_IDENTIFIERS = "person_too_many_identifiers"
    DISPLAY_NAME_IS_ALIAS = "display_name_is_alias"
    TOO_MANY_GROUPS = "too_many_groups"
    TOO_MANY_TOPICS = "too_many_topics"
    TOO_MANY_STREAMS = "too_many_streams"
    IDENTIFIER_TOPIC_NOT_ENABLED = "identifier_topic_not_enabled"
    ALIAS_IS_NAME = "alias_is_name"
    CONTACT_TOO_MANY_ALIASES = "contact_too_many_aliases"
    CONTACT_TOO_MANY_IDENTIFIERS = "contact_too_many_identifiers"
    ONLY_NUMBERS_NAME_USERS = "only_numbers_name_users"
    IDENTIFIER_TAKEN = "identifier_taken"
    IDENTIFIER_ENTERED = "identifier_entered"
    IDENTIFIER_NOT_OPEN = "identifier_not_open"
    IDENTIFIER_CONTACT_UNCLEAR = "identifier_contact_unclear"
    RECOMMEND_CONFIRM = "recommend_confirm"
    RECOMMEND_CONFIRM_NAMED = "recommend_confirm_named"
    RECOMMEND_REJECT_FOREIGN = "recommend_reject_foreign"
    RECOMMEND_REJECT_CONTACTS = "recommend_reject_contacts"
    TITLE_PATTERN_TOO_LONG = "title_pattern_too_long"
    DESCRIPTION_TOO_LONG = "description_too_long"
    TITLE_PATTERN_UNKNOWN = "title_pattern_unknown"
    TEMPLATE_UNKNOWN_VALUE = "template_unknown_value"
    TEMPLATE_UNKNOWN_VALUE_AT = "template_unknown_value_at"
    TAG_OWN_PARENT = "tag_own_parent"
    GROUPS_MANUAL = "groups_manual"
    CLOSED_DOCUMENT_TAGS_ONLY = "closed_document_tags_only"
    TAG_WRONG_SCOPE = "tag_wrong_scope"
    TAG_PARENT_OTHER_SCOPE = "tag_parent_other_scope"
    TAG_UNDER_OWN_CHILD = "tag_under_own_child"
    TAG_TOO_DEEP = "tag_too_deep"
    FIELD_GLOBAL_REQUIRED = "field_global_required"
    FIELD_TYPED_REQUIRED = "field_typed_required"
    FIELD_REQUIRED_OWN_TYPES = "field_required_own_types"
    CHOICE_NEEDS_CHOICES = "choice_needs_choices"
    CHOICES_NOT_UNIQUE = "choices_not_unique"
    ONLY_CHOICE_FIELDS_CHOICES = "only_choice_fields_choices"
    FIELD_NEEDS_TYPE = "field_needs_type"
    FIELD_IS_GLOBAL = "field_is_global"
    FIELD_ONLY_THIS_TYPE = "field_only_this_type"
    FIELD_NOT_FOR_TYPE = "field_not_for_type"
    FIELD_VALUE_REFUSED = "field_value_refused"
    FIELD_IS_TEMPLATE = "field_is_template"
    FIELD_SET_BY_RULES = "field_set_by_rules"
    TEMPLATE_FIELD_NEEDS_TEMPLATE = "template_field_needs_template"
    TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS = "template_only_for_template_fields"
    TEMPLATE_FIELDS_ONLY = "template_fields_only"
    TEMPLATE_FIELDS_CYCLE = "template_fields_cycle"
    TEMPLATE_FIELD_MISSING = "template_field_missing"
    TEMPLATE_FIELD_FAILED = "template_field_failed"
    NOT_A_URL = "not_a_url"
    URL_NOT_HTTP = "url_not_http"
    RECEIPT_IN_FUTURE = "receipt_in_future"
    PERSONAL_SPACE_NAME = "personal_space_name"
    PERSONAL_SPACE_EDITOR = "personal_space_editor"
    SPACE_NEEDS_EDITOR = "space_needs_editor"
    PASSWORD_TOO_SHORT = "password_too_short"
    PASSWORD_TOO_LONG = "password_too_long"
    PASSWORD_IS_USERNAME = "password_is_username"
    EXPIRY_IN_PAST = "expiry_in_past"
    URL_LENGTH = "url_length"
    URL_SPACES = "url_spaces"
    URL_INVALID = "url_invalid"
    URL_SCHEME = "url_scheme"
    URL_NO_HOST = "url_no_host"
    URL_CREDENTIALS = "url_credentials"
    URL_FRAGMENT = "url_fragment"
    WEBHOOK_PRIVATE_ADMINS = "webhook_private_admins"
    WEBHOOK_PRIVATE_NONE = "webhook_private_none"
    HEADER_NAME_INVALID = "header_name_invalid"
    HEADER_RESERVED = "header_reserved"
    HEADER_VALUE_INVALID = "header_value_invalid"
    HEADER_TWICE = "header_twice"
    HEADERS_LIMIT = "headers_limit"
    HEADER_VALUE_MISSING = "header_value_missing"
    ICON_INVALID = "icon_invalid"
    COLOUR_INVALID = "colour_invalid"
    CARD_FIELD_UNKNOWN = "card_field_unknown"
    DUE_FIELD_NOT_DATE = "due_field_not_date"
    FIELD_FILTER_NOT_DATED = "field_filter_not_dated"
    SORT_FIELD_INVALID = "sort_field_invalid"
    SUM_FIELD_INVALID = "sum_field_invalid"
    PATTERN_INVALID = "pattern_invalid"
    PATTERN_TOO_LARGE = "pattern_too_large"
    # how a search searched
    SEARCH_NO_EMBEDDINGS = "search_no_embeddings"
    SEARCH_EMBED_TIMEOUT = "search_embed_timeout"
    SEARCH_EMBED_FAILED = "search_embed_failed"
    SEARCH_EMBED_DIMENSIONS = "search_embed_dimensions"
    SEARCH_INDEX_UNAVAILABLE = "search_index_unavailable"
    SEARCH_NOT_CONFIGURED = "search_not_configured"
    # a classifier the installation does not have
    CLASSIFIER_NOT_CONFIGURED = "classifier_not_configured"
    # why a mailbox could not be reached or read
    MAIL_UNREACHABLE = "mail_unreachable"
    MAIL_TLS_FAILED = "mail_tls_failed"
    MAIL_LOGIN_FAILED = "mail_login_failed"
    MAIL_FOLDER_MISSING = "mail_folder_missing"
    MAIL_SERVER_ERROR = "mail_server_error"
    MAIL_PASSWORD_UNREADABLE = "mail_password_unreadable"
    MAIL_FETCH_FAILED = "mail_fetch_failed"
    MAIL_PASSWORD_AGAIN = "mail_password_again"
    MAILBOX_PAUSED = "mailbox_paused"
    # signing in to a mailbox with OAuth
    MAIL_SIGN_IN_FIRST = "mail_sign_in_first"
    MAIL_OAUTH_ENDED = "mail_oauth_ended"
    MAIL_OAUTH_CLIENT_REFUSED = "mail_oauth_client_refused"
    MAIL_OAUTH_UNREACHABLE = "mail_oauth_unreachable"
    MAIL_OAUTH_FAILED = "mail_oauth_failed"
    MAIL_OAUTH_NOT_LASTING = "mail_oauth_not_lasting"
    MAIL_OAUTH_LOGIN_FAILED = "mail_oauth_login_failed"
    MAIL_OAUTH_UNSUPPORTED = "mail_oauth_unsupported"
    MAIL_OAUTH_UNREADABLE = "mail_oauth_unreadable"
    MAIL_OAUTH_SECRET_AGAIN = "mail_oauth_secret_again"
    MAIL_OAUTH_NO_PUBLIC_URL = "mail_oauth_no_public_url"
    MAIL_TOO_LARGE = "mail_too_large"
    MAIL_ATTACHMENTS_LEFT = "mail_attachments_left"
    MAIL_STEP_FAILED = "mail_step_failed"
    MAIL_STEP_GONE = "mail_step_gone"
    MAIL_RULE_PERSON_GONE = "mail_rule_person_gone"
    MAIL_RULE_SPACE_UNREACHABLE = "mail_rule_space_unreachable"
    MAIL_RULE_TYPE_GONE = "mail_rule_type_gone"
    MAIL_FALLBACK_PERSON_GONE = "mail_fallback_person_gone"
    WEBHOOK_FAILING = "webhook_failing"
    WEBHOOK_TEMPLATE_FACT_KIND_GONE = "webhook_template_fact_kind_gone"
    DELIVERY_WEBHOOK_OFF = "delivery_webhook_off"
    DELIVERY_OWNER_INACTIVE = "delivery_owner_inactive"
    DELIVERY_DOCUMENT_UNAVAILABLE = "delivery_document_unavailable"
    DELIVERY_OWNER_NO_ADMIN = "delivery_owner_no_admin"
    DELIVERY_WEBHOOK_DELETED = "delivery_webhook_deleted"
    DELIVERY_SECRET_UNUSABLE = "delivery_secret_unusable"
    WEBHOOK_HEADERS_AGAIN = "webhook_headers_again"
    MAIL_RULE_UNREADABLE = "mail_rule_unreadable"
    # why an intake folder could not be read, or a file in it not taken
    FOLDER_MISSING = "folder_missing"
    FOLDER_NOT_READABLE = "folder_not_readable"
    FOLDER_NOT_WRITABLE = "folder_not_writable"
    FOLDER_SCAN_FAILED = "folder_scan_failed"
    FOLDER_PAUSED = "folder_paused"
    FOLDER_OVERLAPS = "folder_overlaps"
    FOLDER_OWN_DATA = "folder_own_data"
    FOLDER_FILE_TOO_LARGE = "folder_file_too_large"
    FOLDER_FILE_FAILED = "folder_file_failed"
    FOLDER_AFTER_FAILED = "folder_after_failed"
    FOLDER_FILE_GONE = "folder_file_gone"
    FOLDER_FILE_UNREADABLE = "folder_file_unreadable"
    FOLDER_IO_FAILED = "folder_io_failed"
    FOLDER_LINK = "folder_link"
    FOLDER_RULE_PERSON_GONE = "folder_rule_person_gone"
    FOLDER_RULE_SPACE_UNREACHABLE = "folder_rule_space_unreachable"
    FOLDER_RULE_UNREADABLE = "folder_rule_unreadable"
    FOLDER_FALLBACK_PERSON_GONE = "folder_fallback_person_gone"


TEMPLATES: Mapping[ReasonCode, str] = {
    ReasonCode.TEXT: "{text}",
    ReasonCode.ERROR: "{detail}",
    ReasonCode.SIGNALS_DISAGREE: "the signals disagree: {names:or}",
    ReasonCode.ONLY_SUGGESTED: "'{name}' is only suggested: no signal is sure of it",
    ReasonCode.ONE_SIGNAL_ONLY: "only one signal names '{name}'",
    ReasonCode.ONLY_IDENTIFIER: "only an identifier points to '{name}'",
    ReasonCode.CONTACT_IS_RECIPIENT: "'{contact}' is the recipient, not the sender",
    ReasonCode.CONTACT_IDENTIFIERS_SEVERAL: "identifiers of several contacts stand in the text",
    ReasonCode.CONTACT_IDENTIFIER_OF_OTHER: "an identifier of '{other}' stands in the text",
    ReasonCode.CONTACT_NEW_PROPOSED: "no contact matches '{sender}'; a new contact is proposed",
    ReasonCode.CONTACT_NONE: "no contact recognised",
    ReasonCode.CONTACT_NONE_NO_MODEL: "no contact recognised (the language model did not answer)",
    ReasonCode.CONTACT_NOT_IN_TEXT: "the contact '{contact}' does not appear in the text",
    ReasonCode.SENDER_NOT_A_CONTACT: (
        "'{sender}' is no contact, and only other signals point to '{contact}'"
    ),
    ReasonCode.SENDER_MATCHES_SEVERAL: "'{sender}' matches several contacts",
    ReasonCode.SENDER_ONLY_SIMILAR: "'{sender}' is only similar to the contact '{contact}'",
    ReasonCode.TYPE_NEW_PROPOSED: "no document type fits; a new type '{type}' is proposed",
    ReasonCode.TYPE_NONE: "no document type recognised",
    ReasonCode.TOPIC_WITHOUT_CONTACT: "no contact: a topic is one of a contact's",
    ReasonCode.TOPIC_NONE: "no topic of '{contact}' recognised",
    ReasonCode.TOPIC_CONTACT_SUGGESTED: "the contact '{contact}' is only suggested",
    ReasonCode.SPACE_CHOSEN_BY_PERSON: "a person chose the space",
    ReasonCode.SPACE_NAMED_UNSEEN: "names someone who would not see it there",
    ReasonCode.SPACE_STAYS_FOR_NAMED: (
        "stays: the space the signals name leaves out someone it names"
    ),
    ReasonCode.SPACE_SHOWS_MORE: (
        "suggests another space, which shows it to more people or more of it"
    ),
    ReasonCode.SPACE_HAND_OVER: "suggests handing it over into another user's personal space",
    ReasonCode.SPACE_UPLOADER_UNSEEN: "suggests a space its uploader does not see",
    ReasonCode.SPACE_OTHER: "suggests another space",
    ReasonCode.SPACES_DISAGREE: "the signals name different spaces",
    ReasonCode.DATE_NONE: "no date recognised",
    ReasonCode.DATE_NONE_FROM_MODEL: "no date recognised: {why:reason}",
    ReasonCode.NOT_A_DATE: "'{value}' is not a date",
    ReasonCode.DATE_IMPLAUSIBLE: "{date:date} is not plausible",
    ReasonCode.SAME_AS_DOCUMENT_DATE: "the same date as the document date",
    ReasonCode.NOT_A_PERIOD: "'{value}' is not a period",
    ReasonCode.PERIOD_IMPLAUSIBLE: "{period:period} is not plausible",
    ReasonCode.PERIOD_NO_YEAR: "no year given; the year of the document date is assumed",
    ReasonCode.PERIOD_IN_WORDS: "given only in words, not as dates",
    ReasonCode.SAME_DAY_AS_DOCUMENT_DATE: "the same day as the document date",
    ReasonCode.FIELD_SET_BY_HAND: "'{field}' is set by hand",
    ReasonCode.FIELD_BY_HAND_MISSING: "'{field}' is set by hand and has no value yet",
    ReasonCode.FIELD_NOT_FOUND: "'{field}' was not found",
    ReasonCode.FIELD_NOT_READ_NO_MODEL: "'{field}' was not read: no language model is configured",
    ReasonCode.VALUE_INVALID: "'{value}' is not a valid value of '{field}' ({type:field_type})",
    ReasonCode.QUOTE_NOT_IN_TEXT: "the quoted passage does not appear in the text",
    ReasonCode.QUOTE_MISSING: "no quoted passage",
    ReasonCode.QUOTE_WITHOUT_VALUE: "the quoted passage does not show the value",
    ReasonCode.QUOTE_TOO_SHORT: "the quoted passage is too short to show the value",
    ReasonCode.DATE_NOT_IN_TEXT: "the date does not appear in the text",
    ReasonCode.PERIOD_NOT_IN_TEXT: "the period does not appear in the text",
    ReasonCode.AMOUNT_NOT_IN_TEXT: "the amount does not appear in the text",
    ReasonCode.CURRENCY_NOT_IN_TEXT: "the currency {currency} does not appear in the text",
    ReasonCode.NUMBER_NOT_IN_TEXT: "the number does not appear in the text",
    ReasonCode.LINK_NOT_IN_TEXT: "the link does not appear in the text",
    ReasonCode.TEXT_NOT_IN_TEXT: "the text does not appear in the text",
    ReasonCode.VALUE_READ_UNSURE: "the value was read unsure ({unsure:number}%)",
    ReasonCode.LABEL_APART: "the value does not stand by its label '{label}'",
    ReasonCode.PAGE_POORLY_READ: (
        "page {page:number} was poorly read ({share:percent} of its words unsure)"
    ),
    ReasonCode.PAGE_POORLY_READ_CONTENT: (
        "page {page:number} was poorly read ({share:percent} of its content words unsure)"
    ),
    ReasonCode.SURROUNDINGS_POORLY_READ: (
        "the text around the value was poorly read ({unsure:number} of {words:number} content "
        "words unsure)"
    ),
    ReasonCode.SOURCE_LACKS_CONTACT: "no contact in the source system",
    ReasonCode.SOURCE_LACKS_DOCUMENT_TYPE: "no document type in the source system",
    ReasonCode.SOURCE_LACKS_DOCUMENT_DATE: "no document date in the source system",
    ReasonCode.PAPERLESS_USER_REVIEW: "Paperless user '{name}': to be checked in Lekto",
    ReasonCode.PAPERLESS_CORRESPONDENT_REVIEW: (
        "Paperless correspondent '{name}': to be checked in Lekto"
    ),
    ReasonCode.PAPERLESS_DOCUMENT_TYPE_REVIEW: (
        "Paperless document type '{name}': to be checked in Lekto"
    ),
    ReasonCode.PAPERLESS_TAG_REVIEW: "Paperless tag '{name}': to be checked in Lekto",
    ReasonCode.PAPERLESS_CUSTOM_FIELD_REVIEW: (
        "Paperless custom field '{name}': to be checked in Lekto"
    ),
    ReasonCode.PAPERLESS_STORAGE_PATH_REVIEW: (
        "Paperless storage path '{name}': to be checked in Lekto"
    ),
    ReasonCode.PAPERLESS_ASN_REVIEW: (
        "Paperless archive serial number '{name}': to be checked in Lekto"
    ),
    ReasonCode.FIELD_DOES_NOT_APPLY: "'{field}' does not apply",
    ReasonCode.FIELD_GONE: "the field no longer exists",
    ReasonCode.CONTACT_GONE: "contact {id} no longer exists",
    ReasonCode.DOCUMENT_TYPE_GONE: "document_type {id} no longer exists",
    ReasonCode.TOPIC_GONE: "topic {id} no longer exists",
    ReasonCode.TAG_GONE: "tag {id} no longer exists",
    ReasonCode.SPACE_GONE: "space {id} no longer exists",
    ReasonCode.TAG_IS_GROUP: "tag '{tag}' is a group, not a document tag",
    ReasonCode.RULE_OTHER_SPACE: "the rule belongs to another space",
    ReasonCode.SPACE_NO_RIGHT_ANY_MORE: "no right to file into space '{space}' (any more)",
    ReasonCode.SPACE_NO_RIGHT: "you have no right to file into space '{space}'",
    ReasonCode.SPACE_WIDENS_UNCONFIRMED: (
        "files into the space '{space}', where more people see it or more of it, with an "
        "unconfirmed {fields:fields}; not accepted"
    ),
    ReasonCode.SPACE_WIDENS_NEEDS_CONFIRMED: (
        "files into the space '{space}', where more people see it or more of it, only with a "
        "confirmed {fields:fields}"
    ),
    ReasonCode.REVIEW_ON_ARRIVAL_ONLY: "reviews are forced on arrival only",
    ReasonCode.REVIEW_CONFIRMED: "a person confirmed the review",
    ReasonCode.RULES_DISAGREE: "rules set different values ({values:rule_values})",
    ReasonCode.VALUE_OTHER_NOT_ACCEPTED: (
        "the document has another value ({value:value}); not accepted"
    ),
    ReasonCode.PERSON_DECIDED_FIELD: "a person decided this field",
    ReasonCode.RULE_VALUE_ON_UNCONFIRMED: (
        "a rule set another value on unconfirmed values ({value:value})"
    ),
    ReasonCode.MODEL_VALUE_OTHER: "the model set another value ({value:value})",
    ReasonCode.RULES_VALUE_ON_UNCONFIRMED: (
        "rules: a rule set another value on unconfirmed values ({value:value})"
    ),
    ReasonCode.RULES_MODEL_VALUE_OTHER: "rules: the model set another value ({value:value})",
    ReasonCode.TOPIC_PERSON_CHOSE: "a person chose the topic '{topic}', which it does not enable",
    ReasonCode.TOPIC_NO_CONTACT: "the document has no contact",
    ReasonCode.TOPIC_NOT_ENABLED: "its contact does not enable the topic '{topic}'",
    ReasonCode.TAG_ADDED_AND_REMOVED: "tag '{tag}' is added and removed by rules",
    ReasonCode.TAG_REMOVED_BY_PERSON: "a person removed tag '{tag}'",
    ReasonCode.TAG_SET_BY_PERSON: "a person set tag '{tag}'",
    ReasonCode.TAG_ABOVE_KEPT: "tag '{tag}' is above a tag the document has",
    ReasonCode.TITLE_EMPTY: "the title would be empty",
    ReasonCode.TITLE_YIELDS: "another rule sets the title",
    ReasonCode.VALUE_EMPTY: "the value would be empty",
    ReasonCode.TEMPLATE_MISSING_VALUE: "{path} has no value",
    ReasonCode.TEMPLATE_UNREADABLE: "'{value}' cannot be read as {type:field_type}",
    ReasonCode.NODE_ATTEMPTS_EXHAUSTED: (
        "node did not finish, attempts: {attempts:number} (the worker died or ran out of time each "
        "time)"
    ),
    ReasonCode.NODE_CRASHED: "{error}: {detail}",
    ReasonCode.FILE_NOT_PDF_OR_IMAGE: "the file is no PDF and no image",
    ReasonCode.FILE_DAMAGED: "the file is damaged or not a valid document",
    ReasonCode.FILE_NOT_PROCESSABLE: "the file cannot be processed",
    ReasonCode.PDF_ENCRYPTED: "the PDF is encrypted",
    ReasonCode.PDF_UNREADABLE: "the PDF cannot be read",
    ReasonCode.PDF_UNREADABLE_DETAIL: "the PDF cannot be read: {detail}",
    ReasonCode.PDF_TOO_COMPLEX: "the PDF needs more memory or time than Lekto gives it",
    ReasonCode.MAIL_TOO_COMPLEX: "the mail needs more memory or time than Lekto gives it",
    ReasonCode.IMAGE_UNREADABLE: "the image cannot be read",
    ReasonCode.IMAGE_UNREADABLE_DETAIL: "the image cannot be read: {detail}",
    ReasonCode.IMAGE_TOO_LARGE: (
        "the image has {pixels:number} megapixels; Lekto reads images of up to {max:number} "
        "megapixels"
    ),
    ReasonCode.DOCUMENT_NO_PAGES: "the document has no pages",
    ReasonCode.DOCUMENT_TOO_MANY_PAGES: (
        "the document has {pages:number} pages; Lekto reads documents of up to {max:number} pages"
    ),
    ReasonCode.EDIT_TOO_MANY_PAGES: (
        "a part would have {pages:number} pages; at most {max:number} are allowed"
    ),
    ReasonCode.PREVIEW_TOO_MANY_PAGES: (
        "the file has {pages:number} pages; the preview shows files of up to {max:number} pages"
    ),
    ReasonCode.OCR_FAILED: "{problem:reason}: {detail}",
    ReasonCode.TEXT_UNREADABLE: (
        "the text in the PDF cannot be read (a font without a character map); every page was "
        "recognised from its image"
    ),
    ReasonCode.GLYPHS_REPAIRED: (
        "letters the PDF sets without a usable character map, read with Tesseract from the "
        "image of their word: {count:number} (page {pages})"
    ),
    ReasonCode.GLYPHS_UNREPAIRED: (
        "places the PDF sets without a usable character map that Tesseract could not read, "
        "shown as �: {count:number} (page {pages})"
    ),
    ReasonCode.SIGNATURE_DROPPED: (
        "the original is digitally signed; the archive does not carry the signature (the "
        "original is unchanged)"
    ),
    ReasonCode.COLOURS_CONVERTED: (
        "the colours were converted to RGB to make the archive PDF/A (the original is unchanged)"
    ),
    ReasonCode.NOT_PDFA: "not PDF/A: {detail}",
    ReasonCode.ARCHIVE_NOT_PDFA: "the archive could not be made PDF/A",
    ReasonCode.VISION_READ: (
        "every page was read by the vision language model {model} ({endpoint})"
    ),
    ReasonCode.VISION_READ_PRIMARY: (
        "the vision language model {model} ({endpoint}) read in Tesseract's place, as set for "
        "every scan (page {pages})"
    ),
    ReasonCode.VISION_READ_NO_TEXT: (
        "Tesseract recognised no text: the vision language model {model} ({endpoint}) read "
        "again (page {pages})"
    ),
    ReasonCode.VISION_READ_POOR: (
        "Tesseract read poorly (page {poor}): the vision language model {model} ({endpoint}) "
        "read again (page {pages})"
    ),
    ReasonCode.VISION_FAILED: (
        "the vision language model could not read the pages; the text is Tesseract's ({detail})"
    ),
    ReasonCode.VISION_DISPUTED: (
        "words of the vision language model count as unsure, where Tesseract read a number "
        "otherwise or the check sum of an IBAN fails: {numbers:number}"
    ),
    ReasonCode.VISION_OMITTED: (
        "numbers Tesseract read are missing in the text of the vision language model "
        "(page {pages}): {numbers:number}"
    ),
    ReasonCode.VISION_NOT_CONFIGURED: (
        "a person asked for the vision language model, but none is configured"
    ),
    ReasonCode.NO_TEXT: "no text recognised: the pages are blank or hold only pictures",
    ReasonCode.ONLY_SEPARATOR_SHEETS: "every page is a separator sheet: nothing was split",
    ReasonCode.ANSWER_UNFIT: "the model's answer does not fit the schema: {detail}",
    ReasonCode.PAGE_IMAGES_REFUSED: (
        "the endpoint took no page images ({detail}): the model was asked without them"
    ),
    ReasonCode.NOTHING_RECOGNISED: "nothing recognised: no contact, document type or date",
    ReasonCode.MASTER_DATA_CHANGED: (
        "the master data changed during the node; nothing was applied ({detail})"
    ),
    ReasonCode.METADATA_UNFIT: "the metadata of the source system no longer fits: {detail}",
    ReasonCode.TAKEN_OVER: "taken over from the source system",
    ReasonCode.SPACE_CHANGED_MEANWHILE: ("the space the signals chose changed meanwhile; it stays"),
    ReasonCode.RULES_BACK_AND_FORTH: "rules move it back and forth: {spaces:path}",
    ReasonCode.RULES_CHANGE_UNFIT: "the rules' change does not fit: {detail}",
    ReasonCode.SIGNAL_DID_NOT_RUN: "it did not run",
    ReasonCode.NO_LANGUAGE_MODEL: "no language model is configured",
    ReasonCode.NO_DOCUMENT_TEXT: "the document has no text",
    ReasonCode.NO_CLASSIFIER: "no classifier is configured",
    ReasonCode.CLASSIFIER_UNUSABLE: "the classifier cannot be used: {detail}",
    ReasonCode.CLASSIFIER_UNTRAINED: "no model is trained yet",
    ReasonCode.NEIGHBOURS_OFF: "neighbours are turned off",
    ReasonCode.NO_EMBEDDING_INDEX: "there is no search index with embeddings",
    ReasonCode.TEXT_NOT_EMBEDDED: "the text could not be embedded: {detail}",
    ReasonCode.VECTOR_MISFIT: "the text's vector does not fit the index",
    ReasonCode.NO_UPLOADER: "the document has no active uploader to look from",
    ReasonCode.INDEX_UNAVAILABLE: "the search index cannot be asked: {detail}",
    ReasonCode.NO_SIMILAR: "no similar confirmed document",
    ReasonCode.INPUT_MISSING: "a value is required",
    ReasonCode.INPUT_TOO_SHORT: "at least {min:number} characters",
    ReasonCode.INPUT_TOO_LONG: "at most {max:number} characters",
    ReasonCode.INPUT_TOO_FEW: "at least {min:number} entries",
    ReasonCode.INPUT_TOO_MANY: "at most {max:number} entries",
    ReasonCode.INPUT_TOO_SMALL: "at least {min:number}",
    ReasonCode.INPUT_ABOVE: "more than {min:number}",
    ReasonCode.INPUT_TOO_LARGE: "at most {max:number}",
    ReasonCode.INPUT_BELOW: "less than {max:number}",
    ReasonCode.INPUT_CHOICE: "not one of the allowed values",
    ReasonCode.INPUT_NOT_ID: "not a valid id",
    ReasonCode.INPUT_NOT_DATE: "not a valid date",
    ReasonCode.INPUT_NOT_DATETIME: "not a valid time",
    ReasonCode.INPUT_NOT_NUMBER: "not a number",
    ReasonCode.INPUT_NOT_INTEGER: "not a whole number",
    ReasonCode.INPUT_NOT_BOOLEAN: "not yes or no",
    ReasonCode.INPUT_NOT_TEXT: "not a text",
    ReasonCode.INPUT_NOT_LIST: "not a list",
    ReasonCode.INPUT_NOT_OBJECT: "not an object",
    ReasonCode.INPUT_UNKNOWN: "not allowed here",
    ReasonCode.INPUT_PATTERN: "not in the expected form",
    ReasonCode.INPUT_INVALID: "{detail}",
    ReasonCode.CURSOR_INVALID: "the cursor is invalid",
    ReasonCode.BODY_TOO_LARGE: "the request body is larger than {max:bytes}",
    ReasonCode.UPLOAD_TOO_LARGE: "the file is larger than {max:bytes}",
    ReasonCode.FILE_EMPTY: "the file is empty",
    ReasonCode.FILE_TYPE_UNSUPPORTED: "unsupported file type; supported: {types:media_types}",
    ReasonCode.MAIL_PAGES_NOT_EDITABLE: "the pages of a mail cannot be edited",
    ReasonCode.MAIL_FILE_NOT_REPLACEABLE: "the file of a mail cannot be replaced",
    ReasonCode.PAGES_CHANGED_MEANWHILE: (
        "'{document}' has another file by now: read its pages again and edit those"
    ),
    ReasonCode.SIGN_IN_AS_JSON: "send the sign-in as application/json",
    ReasonCode.WEBHOOK_TESTS_TOO_MANY: (
        "at most {max:number} test deliveries per {seconds:number} seconds; try again later"
    ),
    ReasonCode.IN_USE: "'{name}' is in use",
    ReasonCode.NAME_TAKEN: "'{name}' already exists",
    ReasonCode.TOPIC_CARRIED: (
        "documents of '{contact}' carry the topic '{topic}': give them another topic first"
    ),
    ReasonCode.CONTACT_CHANGED_MEANWHILE: (
        "'{contact}' was changed meanwhile: read it again and make the change from there"
    ),
    ReasonCode.CHOICES_IN_USE: "documents use the choices {choices:list}",
    ReasonCode.VALUES_OUTSIDE_SCOPE: "documents outside the new scope have values",
    ReasonCode.TITLE_PATTERN_USES_FIELD: "the title pattern of '{type}' uses field.{key}",
    ReasonCode.TYPE_HAS_VALUES: "documents of '{type}' have values for '{field}'",
    ReasonCode.TAG_HAS_CHILDREN: "'{tag}' has tags below it",
    ReasonCode.TAG_HAS_CONTACTS: "contacts are in '{tag}'",
    ReasonCode.TAG_HAS_TYPES: "document types are in '{tag}'",
    ReasonCode.TOPIC_ENABLED_BY: "the contacts {contacts:list} enable '{tag}'",
    ReasonCode.TAG_USED_BY_RULES: "'{tag}' is used by the rules {rules:list}",
    ReasonCode.FIELD_USED_BY_PATTERNS: "field.{key} is used by the title patterns of {types:list}",
    ReasonCode.FIELD_USED_BY_RULES: (
        "field.{key} is used by the rules {rules:list}, "
        "in a template or as the date they count from"
    ),
    ReasonCode.FIELD_USED_BY_RETENTION: (
        "field.{key} is the base date of the retention periods of {sources:list}"
    ),
    ReasonCode.FIELD_USED_BY_WEBHOOKS: (
        "field.{key} is used by the templates of the webhooks {webhooks:list}"
    ),
    ReasonCode.FIELD_USED_BY_TEMPLATE_FIELDS: (
        "field.{key} is read by the template fields {fields:list}"
    ),
    ReasonCode.TYPE_USED_BY_TEMPLATE_FIELDS: (
        "related.{key} is read by the template fields {fields:list}"
    ),
    ReasonCode.FIELD_KEY_TAKEN: "'{field}' would be field.{key} in templates, as '{other}' is",
    ReasonCode.IDENTIFIER_OF_PERSON: "'{value}' is an identifier of a person",
    ReasonCode.IDENTIFIER_OF_CONTACT: (
        "'{value}' is already an identifier of the contact '{contact}'"
    ),
    ReasonCode.PROFILE_IDENTIFIER_OF_CONTACT: (
        "'{value}' is an identifier of the contact '{contact}'"
    ),
    ReasonCode.NAME_OF_CONTACT: "'{name}' is already a name of the contact '{contact}'",
    ReasonCode.NAME_TOO_CLOSE: "'{name}' is too close to '{other}' of the contact '{contact}'",
    ReasonCode.LOGO_UPLOADED: "'{contact}' has an uploaded logo; a fetched one never replaces it",
    ReasonCode.LOGO_TYPE: "a logo is a PNG, JPEG, WebP or ICO image",
    ReasonCode.LOGO_UPLOAD_TYPE: "a logo is a PNG, JPEG or WebP image",
    ReasonCode.TRAINING_NEEDS_EXAMPLES: (
        "training needs {needed:number} confirmed documents or decided spaces; so far: "
        "{confirmed:number}"
    ),
    ReasonCode.JOB_NOT_FAILED: "only a failed job can be tried again",
    ReasonCode.JOB_ALREADY_QUEUED: "the same work is queued or running already",
    ReasonCode.JOB_RETRY_IN_DOCUMENT: (
        "a failed processing step is tried again at its document, which then goes on"
    ),
    ReasonCode.RULE_FOLLOWS_TYPE: (
        "the rule of the title pattern of '{type}' follows the document type: change the pattern "
        "there"
    ),
    ReasonCode.PERSONAL_SPACE_UNDELETABLE: "a personal space cannot be deleted",
    ReasonCode.SPACE_NOT_EMPTY: "space '{space}' is not empty",
    ReasonCode.SPACE_HAS_TRASH: (
        "the trash holds documents of space '{space}': an admin deletes them for good there, "
        "or they go when their time is up"
    ),
    ReasonCode.SPACE_NAME_TAKEN: "space '{space}' already exists",
    ReasonCode.NO_WRITE_ACCESS_TO_SPACE: "no write access to space '{space}'",
    ReasonCode.USERNAME_TAKEN: "username '{username}' is taken",
    ReasonCode.LAST_ADMIN: "the last active admin must stay an active admin",
    ReasonCode.USER_DELETION_BLOCKED: (
        "deleting the user needs a decision on these spaces: {spaces:list}"
    ),
    ReasonCode.USER_DELETED: "'{username}' is deleted; restore the user first",
    ReasonCode.USER_NOT_DELETED: "'{username}' is not deleted",
    ReasonCode.DISPLAY_NAME_TAKEN: "'{name}' is the name of another user",
    ReasonCode.USERNAME_OF_OTHER: "username '{username}' is another user's name",
    ReasonCode.LENSES_LIMIT: "at most {max:number} lenses per user",
    ReasonCode.LENS_CONDITION_CYCLE: "a lens cannot contain itself, not through other lenses",
    ReasonCode.LENS_CONDITION_DEPTH: "lenses may contain lenses at most {max:number} deep",
    ReasonCode.LENS_CONDITION_WORDS: (
        "lens '{name}' searches for words: a condition cannot take a search"
    ),
    ReasonCode.LENS_CONDITION_BREAKS: (
        "lens '{name}', which contains this one, would no longer work: {problem:reason}"
    ),
    ReasonCode.CONDITIONS_LIMIT: (
        "a rule or filter has at most {max:number} conditions, those of the lenses it names "
        "counted in"
    ),
    ReasonCode.CONDITIONS_TOO_LONG: (
        "the conditions are too long for an address: fewer conditions or values"
    ),
    ReasonCode.RULES_LIMIT: "at most {max:number} rules per space",
    ReasonCode.WEBHOOKS_LIMIT: "at most {max:number} webhooks per user",
    ReasonCode.MODEL_CALL_TAKEN: (
        "webhook '{webhook}' serves as the model call '{kind:model_call}' already"
    ),
    ReasonCode.MODEL_CALL_ADMINS: "only an admin's webhook serves as a model call",
    ReasonCode.MODEL_CALL_WITHOUT_PUBLIC_URL: (
        "a webhook that serves a model call needs Lekto's public URL: its consumer answers there"
    ),
    ReasonCode.OPEN_FIELDS: "decide the open fields first: {fields:fields}",
    ReasonCode.DUPLICATE_OF: "duplicate of document {id}",
    ReasonCode.NEW_VERSION: "the file changed: check what Lekto reads in it",
    ReasonCode.NEW_VERSION_DIFFERS: "the new version says something else here",
    ReasonCode.DUPLICATE_OF_VERSION: "duplicate of version {version:number} of document {id}",
    ReasonCode.DUPLICATE_UNSEEN: "the file lies in Lekto already, in a space you cannot see",
    ReasonCode.FILE_IN_TRASH: "the file lies in the trash, as document {id}",
    ReasonCode.FILE_IN_TRASH_UNSEEN: "the file lies in the trash, in a space you cannot see",
    ReasonCode.IN_TRASH: "document {id} lies in the trash",
    ReasonCode.RESUBMISSION_IN_PAST: "the resubmission day {day:date} lies before today",
    ReasonCode.RESUBMISSION_NOT_DUE: "document {id} has no resubmission due",
    ReasonCode.RESUBMISSION_BY_PERSON: "a person set the resubmission",
    ReasonCode.RESUBMISSION_WITHOUT_BASE: "the date the resubmission counts from is missing",
    ReasonCode.NOT_IN_TRASH: "document {id} does not lie in the trash",
    ReasonCode.MERGED_INTO_TRASHED: (
        "it was merged into '{title}', which lies in the trash: restore that one first"
    ),
    ReasonCode.MERGED_INTO_TRASHED_UNSEEN: (
        "it was merged into a document you cannot see, which lies in the trash: it has to be "
        "restored first"
    ),
    ReasonCode.MERGED_INTO_UNEDITABLE: (
        "it was merged into '{title}', which you may not edit: restoring it would take versions "
        "from that one"
    ),
    ReasonCode.MERGED_INTO_UNEDITABLE_UNSEEN: (
        "it was merged into a document you cannot see: restoring it would take versions from "
        "that one"
    ),
    ReasonCode.NO_TRASHED_TWIN: (
        "document {id}: only a document whose file lies in the trash is taken in or discarded so"
    ),
    ReasonCode.NO_TEXT_YET: "document has no text yet",
    ReasonCode.NO_STRUCTURE_YET: "document has no structure yet",
    ReasonCode.BEING_PROCESSED: "document {id} is being processed",
    ReasonCode.ONLY_FAILED_RETRIED: "document {id}: only failed processing is retried",
    ReasonCode.RECEIVE_NOT_REPEATABLE: "the receive node cannot be repeated",
    ReasonCode.SEPARATE_NOT_REPEATABLE: (
        "separator sheets are looked for only when a document comes in"
    ),
    ReasonCode.NOT_WAITING_FOR_CONFIRMATION: "document {id} is not waiting for confirmation",
    ReasonCode.STILL_RUNNING: "document {id}: {nodes:nodes} is still running; confirm afterwards",
    ReasonCode.NO_TEXT_TO_EXTRACT: "document {id} has no text to extract from",
    ReasonCode.NO_VISION_MODEL: "no vision language model is configured",
    ReasonCode.CANNOT_SKIP: "processing stopped at {nodes:nodes}; cannot skip it",
    ReasonCode.UNCERTAIN_BEFORE_FILING: (
        "document {id} has uncertain results; confirm them before filing"
    ),
    ReasonCode.INVALID_CREDENTIALS: "invalid username or password",
    ReasonCode.INVALID_ONE_TIME_CODE: "invalid one-time code",
    ReasonCode.SECOND_FACTOR_REQUIRED: "a one-time code is required",
    ReasonCode.ACCOUNT_INACTIVE: "the account is not active",
    ReasonCode.AUTHENTICATION_REQUIRED: "authentication is required",
    ReasonCode.SESSION_EXPIRED: "the session has expired",
    ReasonCode.TOKEN_INVALID: "the token is invalid or has expired",
    ReasonCode.WRONG_PASSWORD: "the current password is wrong",
    ReasonCode.TOTP_ALREADY_ON: "TOTP is already on; turn it off first",
    ReasonCode.TOTP_NEEDS_PASSWORD: (
        "the second factor guards the sign-in with a password, which the account has not"
    ),
    ReasonCode.NO_TOTP_SETUP: "no TOTP setup to confirm",
    ReasonCode.TOTP_OFF: "TOTP is off",
    ReasonCode.CODE_INVALID: "the code is not valid",
    ReasonCode.TOTP_SECRET_UNREADABLE: (
        "the secret of the second factor cannot be read (was the secret key changed?); use a "
        "recovery code, have an admin turn it off, or set it up again"
    ),
    ReasonCode.READ_ONLY_TOKEN: "this API token may only read",
    ReasonCode.UPLOAD_ONLY_TOKEN: "this API token may only upload documents",
    ReasonCode.UPLOAD_ONLY_TOKEN_FIELDS: (
        "this API token uploads only for its own user, without {fields:list}"
    ),
    ReasonCode.TOKEN_LACKS_RIGHT: "this API token lacks the right {right:right}",
    ReasonCode.TOKEN_RIGHTS_EMPTY: "an API token needs at least one right",
    ReasonCode.TOKEN_ADMIN_RIGHTS: "only an admin's API token carries admin rights",
    ReasonCode.TOKEN_RIGHT_NOT_HELD: (
        "an API token carries only rights its user holds; {right:right} is not among them"
    ),
    ReasonCode.RIGHT_MISSING: "this needs the right {right:right}, which a role gives",
    ReasonCode.ROLE_RIGHT_INVALID: "a role cannot give the right {right:right}",
    ReasonCode.ROLES_FROM_PROVIDER: (
        "the identity provider gives the roles of '{username}'; change them there"
    ),
    ReasonCode.PROPOSAL_DECIDED: "the proposal '{name}' is decided already",
    ReasonCode.PROPOSAL_OF_OTHER_KIND: "'{name}' is proposed as another kind of master data",
    ReasonCode.PUSH_OFF: "notifications are off on this server",
    ReasonCode.PUSH_ENDPOINT_REFUSED: "the device's push address is no known push service's",
    ReasonCode.PUSH_KEYS_INVALID: "the device's keys are not valid",
    ReasonCode.PUSH_DEVICES_LIMIT: "at most {max:number} devices receive notifications",
    ReasonCode.CSRF_MISSING: "the header {header} is missing or wrong",
    ReasonCode.SESSION_NEEDED: "this needs a signed-in session, not an API token",
    ReasonCode.OIDC_MISMATCH: "the sign-in does not match the one started here",
    ReasonCode.OIDC_RELINK: "sign in again to link the account",
    ReasonCode.OIDC_LINKED_ELSEWHERE: "this account is linked to another user",
    ReasonCode.OIDC_NO_ACCOUNT: "no account here is linked to this sign-in",
    ReasonCode.OIDC_PASSWORD_FIRST: "set a password first; without it you could not sign in",
    ReasonCode.NOT_FOUND: "{kind:thing} {id} not found",
    ReasonCode.PAGE_NOT_FOUND: "page {page:number} of document {id} not found",
    ReasonCode.VERSION_NOT_FOUND: "version {number:number} of document {id} not found",
    ReasonCode.FILE_NOT_FOUND: "{file:thing} of document {id} not found",
    ReasonCode.RULE_VERSION_NOT_FOUND: "version {number:number} of rule {id} not found",
    ReasonCode.NAME_EMPTY: "{what:thing} must not be empty",
    ReasonCode.NAME_TOO_LONG: "{what:thing} must have at most {max:number} characters",
    ReasonCode.ADMINS_ONLY: "only admins {action:action}",
    ReasonCode.EDITORS_ONLY: "only editors and admins {action:action}",
    ReasonCode.ADMINS_CANNOT: "admins cannot {action:action}",
    ReasonCode.NO_WRITE_ACCESS_TO_DOCUMENT: "no write access to document {id}",
    ReasonCode.SESSION_NEEDED_CREATE_USER: (
        "this needs a signed-in session: an API token can only create users with the role "
        "'user' and no password"
    ),
    ReasonCode.SESSION_NEEDED_ROLE: (
        "this needs a signed-in session: an API token cannot change a role or the state of an admin"
    ),
    ReasonCode.SESSION_NEEDED_PROFILE: (
        "this needs a signed-in session: an API token sets only the display name, the e-mail "
        "address and the aliases"
    ),
    ReasonCode.PROFILE_OWN_ONLY: "only the user and admins see and change a profile",
    ReasonCode.PERSONAL_SPACE_DESCRIBE: "only its user and admins describe the personal space {id}",
    ReasonCode.SPACE_MANAGE: "only editors and admins manage space {id}",
    ReasonCode.SPACE_MEMBERS_PERSONAL: "only its user and admins choose the members of space {id}",
    ReasonCode.SPACE_MEMBERS: "only editors and admins choose the members of space {id}",
    ReasonCode.SPACE_RULE_APPLY: "only the space's editors and admins apply a space rule",
    ReasonCode.RULE_APPLY_TOO_MANY: "select at most {max:number} documents",
    ReasonCode.RULE_DISABLED_DELETED: "{kind:thing} '{name}' was deleted",
    ReasonCode.RULE_DISABLED_PERSONAL_SPACE: "the personal space of '{user}' was deleted",
    ReasonCode.RULE_DISABLED_CHOICE: "field '{field}' no longer allows a value the rule uses",
    ReasonCode.RULE_FACT_KIND_GONE: (
        "a condition on '{kind}', a kind of number Lekto no longer knows, was removed"
    ),
    ReasonCode.RULE_FACT_ROLE_GONE: (
        "a condition on '{kind}' no longer tells a number the document refers to"
    ),
    ReasonCode.RULE_TEMPLATE_FACT_KIND_GONE: (
        "a template writes '{kind}', a kind of number Lekto no longer knows"
    ),
    ReasonCode.RULE_CONDITIONS_DROPPED: (
        "an update dropped every condition of this version of rule '{rule}' or of one of its "
        "condition steps: it matches no document and is neither saved, applied nor activated"
    ),
    ReasonCode.RULE_WEBHOOK_GONE: (
        "rule '{rule}': its webhook is gone or no longer belongs to whoever saved the rule; "
        "nothing sent"
    ),
    ReasonCode.RULE_WEBHOOK_UNREADABLE: (
        "rule '{rule}': the owner of its webhook may not read the document; nothing sent"
    ),
    ReasonCode.TASK_NO_ANSWER: "webhook '{webhook}' gave no answer in time",
    ReasonCode.TASK_ERROR: "webhook '{webhook}' answered with an error: {reason}",
    ReasonCode.TASK_INVALID: "the answer of webhook '{webhook}' is invalid: {detail}",
    ReasonCode.TASK_TOO_LARGE: "the answer of webhook '{webhook}' is larger than {limit:bytes}",
    ReasonCode.TASK_UNDELIVERED: (
        "the request could not be delivered to webhook '{webhook}': {error}"
    ),
    ReasonCode.TASK_RUN_OVER: "the document was processed again or deleted",
    ReasonCode.TASK_RUN_STOPPED: (
        "processing failed meanwhile: nothing was sent to webhook '{webhook}'"
    ),
    ReasonCode.RULE_ASKS_ON_ARRIVAL: (
        "rule '{rule}' asks a webhook: it runs on arrival only, not on existing documents"
    ),
    ReasonCode.RULE_ASKS_WITHOUT_PUBLIC_URL: (
        "a step that asks a webhook needs Lekto's public URL: its consumer answers there"
    ),
    ReasonCode.RULE_NOTIFIES_NON_MEMBER: (
        "the rule of space '{space}' notifies '{user}', who is no member of it: a space's rule "
        "notifies its members only"
    ),
    ReasonCode.TASK_NO_PUBLIC_URL: (
        "nothing was sent to webhook '{webhook}': without Lekto's public URL its consumer "
        "would not know where to answer"
    ),
    ReasonCode.TASK_TOKEN_INVALID: "unknown task or token, or its time is up",
    ReasonCode.TASK_LINK_INVALID: "unknown or altered link, or its time is up",
    ReasonCode.TASK_OVER: (
        "the task was answered already, or its document was processed again or deleted"
    ),
    ReasonCode.SKIP_CHANGED_MEANWHILE: "changed meanwhile; not applied",
    ReasonCode.SKIP_NOT_AVAILABLE: "not available",
    ReasonCode.BULK_TOO_MANY: "at most {max:number} documents at once",
    ReasonCode.BULK_SEARCH_TOO_WIDE: (
        "with these filters a search checks the first {max:number} hits of the index, and it "
        "has more: narrow the search to act on all its hits"
    ),
    ReasonCode.BULK_IDS_AND_FILTER: "name the documents or give a filter, not both",
    ReasonCode.PRESET_YAML_UNREADABLE: "line {line:number}: {detail}",
    ReasonCode.PRESET_TOO_LARGE: "a preset has at most {max:bytes}",
    ReasonCode.PRESET_TOO_MANY: "a preset holds at most {max:number} things",
    ReasonCode.PRESET_SECTION_UNKNOWN: (
        "line {line:number}: '{section}' is no section of a preset; not taken"
    ),
    ReasonCode.PRESET_NAME_MISSING: (
        "line {line:number}: an entry of '{section}' without a name; not taken"
    ),
    ReasonCode.PRESET_DUPLICATE: (
        "line {line:number}: the {kind:thing} '{name}' stands twice; only the first is taken"
    ),
    ReasonCode.PRESET_SETTING_UNKNOWN: (
        "line {line:number}: '{setting}' is no setting of a {kind:thing}; not taken"
    ),
    ReasonCode.PRESET_SETTING_UNREADABLE: "line {line:number}: '{setting}': {detail}; not taken",
    ReasonCode.PRESET_UNREADABLE: (
        "line {line:number}: the {kind:thing} '{name}' cannot be taken: {detail}"
    ),
    ReasonCode.PRESET_UNASSIGNED: (
        "it needs the {kind:thing} '{name}', which is neither taken from the preset nor assigned"
    ),
    ReasonCode.PRESET_WEBHOOK_URL_MISSING: (
        "the webhook '{name}' is created from the preset and needs a URL"
    ),
    ReasonCode.PRESET_REFUSED: (
        "line {line:number}: the {kind:thing} '{name}' cannot be taken: {problem:reason}"
    ),
    ReasonCode.PRESET_SOURCE_OFF: "reading lekto-presets is switched off",
    ReasonCode.PRESET_SOURCE_UNREACHABLE: "lekto-presets could not be read: {detail}",
    ReasonCode.PRESET_NOT_FOUND: "lekto-presets has no preset '{path}'",
    ReasonCode.NOT_IBAN: "'{value}' is not a valid IBAN",
    ReasonCode.FACT_KIND_UNKNOWN: "'{kind}' is no kind of fact Lekto knows",
    ReasonCode.FACT_NOT_IN_TEXT: "'{value}' does not appear in the text",
    ReasonCode.FACT_NOT_ASKED: "a fact '{kind:identifier_kind}' was not asked for",
    ReasonCode.HOLDER_NOT_LISTED: "'{value}' was not among the numbers asked about",
    ReasonCode.HOLDER_KIND_UNKNOWN: "'{holder}' is no holder Lekto knows",
    ReasonCode.HOLDER_NAME_NOT_NEAR: "the name '{name}' does not stand near the number",
    ReasonCode.REF_UNKNOWN: (
        "the reference names no value of this kind that you can see; it is damaged, comes from "
        "another instance or names a value only in documents you cannot see"
    ),
    ReasonCode.FACT_CRITERION_EMPTY: "a filter by facts names a kind, or a kind with its value",
    ReasonCode.FACT_FILTER_OF_PERSON: "only admins find documents by a person's numbers",
    ReasonCode.RULE_FACT_OF_PERSON: "only admins write rules on a person's numbers",
    ReasonCode.RELATION_EXISTS: "the documents are related already",
    ReasonCode.RELATION_NOT_FOUND: "the documents are not related",
    ReasonCode.RELATION_TO_ITSELF: "a document does not refer to itself",
    ReasonCode.FACT_OF_A_PERSON: "the value is one of a person's numbers",
    ReasonCode.FACT_NOT_FOUND: "the document has no fact {kind:identifier_kind} '{value}'",
    ReasonCode.FACT_EXISTS: "the document has the fact {kind:identifier_kind} '{value}' already",
    ReasonCode.FACT_OF_PERSON: "only admins decide the facts that are a person's alone",
    ReasonCode.FACT_NOT_AT_CONTACT: (
        "a {kind:identifier_kind} is corrected at the contact only on a document with a "
        "contact, and only for the kinds a contact keeps"
    ),
    ReasonCode.NOT_OF_KIND: "'{value}' is no valid {kind:identifier_kind}",
    ReasonCode.NOT_CUSTOMER_NUMBER: (
        "'{value}' is no customer number ({min:number} to {max:number} letters and digits, "
        "one a digit)"
    ),
    ReasonCode.NOT_PERSONNEL_NUMBER: (
        "'{value}' is no personnel number ({min:number} to {max:number} letters and digits, "
        "one a digit)"
    ),
    ReasonCode.NOT_DOMAIN: "'{value}' is not a domain",
    ReasonCode.FREE_MAIL_DOMAIN: "'{value}' is a free mail provider, not one contact's",
    ReasonCode.NOT_TAX_ID: "'{value}' is not a valid tax ID (11 digits, check digit)",
    ReasonCode.NOT_SOCIAL_SECURITY_NUMBER: (
        "'{value}' is not a valid social security number (12 characters, check digit)"
    ),
    ReasonCode.NOT_HEALTH_INSURANCE_NUMBER: (
        "'{value}' is not a valid health insurance number (a letter, 9 digits)"
    ),
    ReasonCode.NOT_EMAIL_ADDRESS: "'{value}' is not an e-mail address",
    ReasonCode.BIRTH_DATE_TOO_EARLY: "a birth date before {date:date}",
    ReasonCode.BIRTH_DATE_IN_FUTURE: "a birth date in the future",
    ReasonCode.PERSON_TOO_MANY_ALIASES: "at most {max:number} aliases",
    ReasonCode.PERSON_TOO_MANY_IDENTIFIERS: "at most {max:number} identifiers",
    ReasonCode.DISPLAY_NAME_IS_ALIAS: "'{name}' is the display name and an alias",
    ReasonCode.TOO_MANY_GROUPS: "at most {max:number} groups",
    ReasonCode.TOO_MANY_TOPICS: "a contact enables at most {max:number} topics",
    ReasonCode.TOO_MANY_STREAMS: "at most {max:number} open event streams per user",
    ReasonCode.IDENTIFIER_TOPIC_NOT_ENABLED: (
        "the topic of the identifier '{value}' is none the contact enables"
    ),
    ReasonCode.ALIAS_IS_NAME: "the alias '{alias}' is the contact's name",
    ReasonCode.CONTACT_TOO_MANY_ALIASES: "a contact has at most {max:number} aliases",
    ReasonCode.CONTACT_TOO_MANY_IDENTIFIERS: "a contact has at most {max:number} identifiers",
    ReasonCode.ONLY_NUMBERS_NAME_USERS: (
        "only a customer, contract or personnel number names the user it belongs to"
    ),
    ReasonCode.IDENTIFIER_TAKEN: "'{value}' is already taken",
    ReasonCode.IDENTIFIER_ENTERED: "'{value}' is entered at the contact by hand",
    ReasonCode.IDENTIFIER_NOT_OPEN: "'{value}' is no longer open",
    ReasonCode.RECOMMEND_CONFIRM: (
        "in {count:number} confirmed documents of '{name}', with no other contact"
    ),
    ReasonCode.RECOMMEND_CONFIRM_NAMED: "{count:number} documents name '{name}' as its holder",
    ReasonCode.RECOMMEND_REJECT_FOREIGN: (
        "documents of '{name}' where it is someone else's: {count:number}"
    ),
    ReasonCode.RECOMMEND_REJECT_CONTACTS: "in documents of {count:number} contacts",
    ReasonCode.IDENTIFIER_CONTACT_UNCLEAR: (
        "'{value}' stands in documents of several contacts: choose the contact"
    ),
    ReasonCode.TITLE_PATTERN_TOO_LONG: "a title pattern is at most {max:number} characters",
    ReasonCode.DESCRIPTION_TOO_LONG: "description must not be longer than {max:number} characters",
    ReasonCode.TITLE_PATTERN_UNKNOWN: (
        "the title pattern uses {value}, which a template of '{type}' does not know (fields: "
        "field.<key> of those that apply to the type)"
    ),
    ReasonCode.TEMPLATE_UNKNOWN_VALUE: "unknown value {value}",
    ReasonCode.TEMPLATE_UNKNOWN_VALUE_AT: (
        "{at}: unknown value {value}; templates know {known:list}, field.<key> of an existing "
        "field and steps.<name> of a step before that asks"
    ),
    ReasonCode.TAG_OWN_PARENT: "a tag cannot be its own parent",
    ReasonCode.GROUPS_MANUAL: "groups are set by hand only (assignment 'manual')",
    ReasonCode.CLOSED_DOCUMENT_TAGS_ONLY: "only a document tag can be closed",
    ReasonCode.TAG_WRONG_SCOPE: "'{tag}' is a {scope:thing}, not a {expected:thing}",
    ReasonCode.TAG_PARENT_OTHER_SCOPE: (
        "'{parent}' is a tag of another scope: a parent tag has the scope of its children"
    ),
    ReasonCode.TAG_UNDER_OWN_CHILD: "'{tag}' cannot go under '{parent}', which is below it",
    ReasonCode.TAG_TOO_DEEP: "tags are nested at most {max:number} levels deep",
    ReasonCode.FIELD_GLOBAL_REQUIRED: "a global field is required by `required`, not per type",
    ReasonCode.FIELD_TYPED_REQUIRED: "a typed field is required per type",
    ReasonCode.FIELD_REQUIRED_OWN_TYPES: "a field can only be required for its own types",
    ReasonCode.CHOICE_NEEDS_CHOICES: "a choice field needs at least one choice",
    ReasonCode.CHOICES_NOT_UNIQUE: "choices must be unique",
    ReasonCode.ONLY_CHOICE_FIELDS_CHOICES: "only choice fields have choices",
    ReasonCode.FIELD_NEEDS_TYPE: "give at least one document type, or null for global",
    ReasonCode.FIELD_IS_TEMPLATE: "'{name}' is computed from its template: nothing else sets it",
    ReasonCode.FIELD_SET_BY_RULES: (
        "the rules {rules:list} set '{name}': a field set by rules cannot be computed from a"
        " template"
    ),
    ReasonCode.TEMPLATE_FIELD_NEEDS_TEMPLATE: "a field computed from a template needs a template",
    ReasonCode.TEMPLATE_ONLY_FOR_TEMPLATE_FIELDS: (
        "only a field computed from a template (assignment 'template') has a template"
    ),
    ReasonCode.TEMPLATE_FIELDS_ONLY: "only fields are computed from a template, tags are not",
    ReasonCode.TEMPLATE_FIELD_MISSING: "'{field}' is computed empty: its template misses {value}",
    ReasonCode.TEMPLATE_FIELD_FAILED: "'{field}' is computed empty: {error}",
    ReasonCode.TEMPLATE_FIELDS_CYCLE: (
        "the template fields {fields:list} read each other: a template field cannot read"
        " itself, through other fields or related documents either"
    ),
    ReasonCode.FIELD_IS_GLOBAL: "'{field}' is global: it belongs to every type",
    ReasonCode.FIELD_ONLY_THIS_TYPE: (
        "'{field}' belongs to no other type: give it one or delete it in its own dialog"
    ),
    ReasonCode.FIELD_NOT_FOR_TYPE: "field '{field}' does not apply to this document type",
    ReasonCode.FIELD_VALUE_REFUSED: (
        "field '{field}' takes {type:field_type} and does not accept {value}"
    ),
    ReasonCode.NOT_A_URL: "invalid URL '{value}'",
    ReasonCode.URL_NOT_HTTP: "URL must be absolute http(s), got '{value}'",
    ReasonCode.RECEIPT_IN_FUTURE: "created_at: not in the future",
    ReasonCode.PERSONAL_SPACE_NAME: "a personal space keeps its name",
    ReasonCode.PERSONAL_SPACE_EDITOR: "the user of a personal space always edits it",
    ReasonCode.SPACE_NEEDS_EDITOR: "a space keeps at least one editor",
    ReasonCode.PASSWORD_TOO_SHORT: "the password must have at least {min:number} characters",
    ReasonCode.PASSWORD_TOO_LONG: "the password must have at most {max:number} characters",
    ReasonCode.PASSWORD_IS_USERNAME: "the password must not be the username",
    ReasonCode.EXPIRY_IN_PAST: "the expiry must be in the future",
    ReasonCode.URL_LENGTH: "the URL must have 1 to {max:number} characters",
    ReasonCode.URL_SPACES: "the URL must not contain spaces or control characters",
    ReasonCode.URL_INVALID: "the URL is not valid",
    ReasonCode.URL_SCHEME: "the URL must start with http:// or https://",
    ReasonCode.URL_NO_HOST: "the URL needs a host",
    ReasonCode.URL_CREDENTIALS: "the URL must not contain a username or password",
    ReasonCode.URL_FRAGMENT: "the URL must not have a fragment",
    ReasonCode.WEBHOOK_PRIVATE_ADMINS: (
        "only the webhook of an admin or a role with manage:private_webhooks may reach an "
        "address in the own network; others reach public addresses"
    ),
    ReasonCode.WEBHOOK_PRIVATE_NONE: "no webhook may reach an address in the own network",
    ReasonCode.HEADER_NAME_INVALID: "'{name}' is no valid header name",
    ReasonCode.HEADER_RESERVED: "Lekto sets the header '{name}' itself",
    ReasonCode.HEADER_VALUE_INVALID: (
        "the value of '{name}' must have 1 to {max:number} printable ASCII characters, spaces "
        "only inside"
    ),
    ReasonCode.HEADER_TWICE: "the header '{name}' is given twice",
    ReasonCode.HEADERS_LIMIT: "at most {max:number} headers",
    ReasonCode.HEADER_VALUE_MISSING: "give a value for the new header '{name}'",
    ReasonCode.ICON_INVALID: (
        "'{icon}' is no icon name (lower-case letters, digits and hyphens, at most "
        "{max:number} characters)"
    ),
    ReasonCode.COLOUR_INVALID: "'{colour}' is no colour: one of the palette or #rrggbb",
    ReasonCode.CARD_FIELD_UNKNOWN: "card_field_ids: no field {id}",
    ReasonCode.DUE_FIELD_NOT_DATE: "due_field_id: not a date field",
    ReasonCode.FIELD_FILTER_NOT_DATED: (
        "field_id: not a date or period field, which field_from and field_to need"
    ),
    ReasonCode.SORT_FIELD_INVALID: (
        "sort_field_id: not a field a list sorts by (date, period, number or amount)"
    ),
    ReasonCode.SUM_FIELD_INVALID: "field_id: not a field a list adds up (number or amount)",
    ReasonCode.PATTERN_INVALID: "invalid pattern '{pattern}': {detail}",
    ReasonCode.PATTERN_TOO_LARGE: (
        "pattern '{pattern}' is too large: its repetitions add up to more than {max:number} "
        "characters"
    ),
    ReasonCode.SEARCH_NO_EMBEDDINGS: "searched by words only: no embeddings are set up",
    ReasonCode.SEARCH_EMBED_TIMEOUT: (
        "searched by words only: the meaning of the query was not ready in time (limit: "
        "{seconds:number} s)"
    ),
    ReasonCode.SEARCH_EMBED_FAILED: (
        "searched by words only: the embedding service could not give the meaning of the query"
    ),
    ReasonCode.SEARCH_EMBED_DIMENSIONS: (
        "searched by words only: the query's vector has {got:number} numbers, the index "
        "{wanted:number}"
    ),
    ReasonCode.SEARCH_INDEX_UNAVAILABLE: (
        "the full-text search cannot be reached; the list and its filters work without it"
    ),
    ReasonCode.SEARCH_NOT_CONFIGURED: "this installation has no search index",
    ReasonCode.CLASSIFIER_NOT_CONFIGURED: "no classifier is configured",
    ReasonCode.MAIL_UNREACHABLE: "the mail server {host} cannot be reached",
    ReasonCode.MAIL_TLS_FAILED: "no secure connection to the mail server {host}",
    ReasonCode.MAIL_LOGIN_FAILED: "the mail server refused the username or the password",
    ReasonCode.MAIL_FOLDER_MISSING: "the mailbox has no folder '{folder}'",
    ReasonCode.MAIL_SERVER_ERROR: "the mail server answered with an error: {detail}",
    ReasonCode.MAIL_PASSWORD_UNREADABLE: (
        "the stored password cannot be read (was the secret key changed?); enter it again"
    ),
    ReasonCode.MAIL_FETCH_FAILED: (
        "fetching stopped at an error in Lekto; the next fetch tries again"
    ),
    ReasonCode.MAIL_PASSWORD_AGAIN: (
        "for another server, port, encryption or user, enter the password again"
    ),
    ReasonCode.MAILBOX_PAUSED: "the mailbox is paused; activate it to fetch",
    ReasonCode.MAIL_SIGN_IN_FIRST: "nobody signed in for the mailbox yet; sign in at its provider",
    ReasonCode.MAIL_OAUTH_ENDED: "{provider} ended the access to the mailbox; sign in again",
    ReasonCode.MAIL_OAUTH_CLIENT_REFUSED: (
        "{provider} refused the client ID or the client secret (did the secret expire?)"
    ),
    ReasonCode.MAIL_OAUTH_UNREACHABLE: "{provider} cannot be reached for the sign-in",
    ReasonCode.MAIL_OAUTH_FAILED: "{provider} answered the sign-in with an error: {detail}",
    ReasonCode.MAIL_OAUTH_NOT_LASTING: (
        "{provider} gave no lasting access (no refresh token); does a permission for it lack?"
    ),
    ReasonCode.MAIL_OAUTH_LOGIN_FAILED: (
        "the mail server refused the access: does the account signed in with reach the mailbox of "
        "the user, and is IMAP on there?"
    ),
    ReasonCode.MAIL_OAUTH_UNSUPPORTED: "the mail server takes no sign-in with OAuth (XOAUTH2)",
    ReasonCode.MAIL_OAUTH_UNREADABLE: (
        "the stored sign-in cannot be read (was the secret key changed?); enter the client secret "
        "again and sign in"
    ),
    ReasonCode.MAIL_OAUTH_SECRET_AGAIN: (
        "for another client ID or provider, enter the client secret again"
    ),
    ReasonCode.MAIL_OAUTH_NO_PUBLIC_URL: (
        "nobody can sign in: without Lekto's public URL the provider would not know where to send "
        "the browser back"
    ),
    ReasonCode.MAIL_TOO_LARGE: (
        "the mail '{subject}' has {size:number} MB; Lekto fetches mails of up to {max:number} MB"
    ),
    ReasonCode.MAIL_ATTACHMENTS_LEFT: (
        "only the first {max:number} attachments were taken; not taken: {count:number} (the "
        "cover letter names them)"
    ),
    ReasonCode.MAIL_STEP_FAILED: (
        "on the server, '{step:thing}' failed for the mail '{subject}': {detail}"
    ),
    ReasonCode.MAIL_STEP_GONE: "the mail was no longer in its folder",
    ReasonCode.MAIL_RULE_PERSON_GONE: "the person it takes mails for is deleted or deactivated",
    ReasonCode.MAIL_RULE_SPACE_UNREACHABLE: (
        "its space is deleted, or the person it takes mails for no longer edits it"
    ),
    ReasonCode.MAIL_RULE_TYPE_GONE: "the document type of the mail text is deleted",
    ReasonCode.MAIL_FALLBACK_PERSON_GONE: (
        "'{user}', for whom it took every mail without a rule, is deleted or deactivated: "
        "such mails are not taken now"
    ),
    ReasonCode.WEBHOOK_FAILING: "Lekto paused it after repeated failed deliveries",
    ReasonCode.WEBHOOK_TEMPLATE_FACT_KIND_GONE: (
        "Lekto paused it: its body writes '{kind}', a kind of number Lekto no longer knows"
    ),
    ReasonCode.DELIVERY_WEBHOOK_OFF: "the webhook is paused",
    ReasonCode.DELIVERY_OWNER_INACTIVE: "the owner's account is not active",
    ReasonCode.DELIVERY_DOCUMENT_UNAVAILABLE: "the document is not available to the owner",
    ReasonCode.DELIVERY_OWNER_NO_ADMIN: "the owner is no admin any more",
    ReasonCode.DELIVERY_WEBHOOK_DELETED: "the webhook was deleted",
    ReasonCode.WEBHOOK_HEADERS_AGAIN: "for another address, enter the values of the headers again",
    ReasonCode.DELIVERY_SECRET_UNUSABLE: (
        "the secret or the header values cannot be used (was the secret key changed?)"
    ),
    ReasonCode.MAIL_RULE_UNREADABLE: (
        "its stored conditions or steps cannot be read: {detail}; edit it and save it with "
        "both anew"
    ),
    ReasonCode.FOLDER_MISSING: "there is no folder {path} in the container",
    ReasonCode.FOLDER_NOT_READABLE: "Lekto may not read the folder {path}",
    ReasonCode.FOLDER_NOT_WRITABLE: (
        "Lekto may not write in the folder {path}, so it cannot delete or move files there"
    ),
    ReasonCode.FOLDER_SCAN_FAILED: (
        "reading the folder stopped at an error in Lekto; the next run tries again"
    ),
    ReasonCode.FOLDER_PAUSED: "the folder is paused; activate it to read it",
    ReasonCode.FOLDER_OVERLAPS: "{path} lies in the folder '{name}', or holds it",
    ReasonCode.FOLDER_OWN_DATA: "{path} lies in {own}, where Lekto keeps its own data, or holds it",
    ReasonCode.FOLDER_FILE_TOO_LARGE: (
        "the file has {size:number} MB; Lekto takes files of up to {max:number} MB"
    ),
    ReasonCode.FOLDER_FILE_FAILED: "the file '{file}' could not be taken: {detail}",
    ReasonCode.FOLDER_AFTER_FAILED: "the file '{file}' could not be deleted or moved: {detail}",
    ReasonCode.FOLDER_FILE_GONE: "the file '{file}' is no longer there",
    ReasonCode.FOLDER_FILE_UNREADABLE: "Lekto may not read the file '{file}'",
    ReasonCode.FOLDER_IO_FAILED: "the file system refused at {path}: {detail}",
    ReasonCode.FOLDER_LINK: "{path} is a link; Lekto follows no link in a folder or its targets",
    ReasonCode.FOLDER_RULE_PERSON_GONE: ("the person it takes files for is deleted or deactivated"),
    ReasonCode.FOLDER_RULE_SPACE_UNREACHABLE: (
        "its space is deleted, or the person it takes files for no longer edits it"
    ),
    ReasonCode.FOLDER_RULE_UNREADABLE: (
        "its stored conditions cannot be read: {detail}; edit it and save it with them anew"
    ),
    ReasonCode.FOLDER_FALLBACK_PERSON_GONE: (
        "'{user}', for whom it took every file without a rule, is deleted or deactivated: "
        "such files stay in the folder now"
    ),
}


class Thing(StrEnum):
    """What a reason names (`NOT_FOUND`, `NAME_EMPTY`, `RULE_DISABLED_DELETED` and the others
    with a parameter of the kind `thing`): the nouns the core writes, in English as they stand
    in the text. Clients word them in their language (`x-things` of the OpenAPI document). A
    noun is added here when the core starts to name something; a test reads the code for nouns
    that are missing."""

    API_TOKEN = "API token"
    ALIAS = "alias"
    ARCHIVE = "archive"
    BULK_OPERATION = "bulk operation"
    CHOICE = "choice"
    CLASSIFIER_MODEL = "classifier model"
    CONTACT = "contact"
    CONTACT_GROUP = "contact group"
    CREDENTIAL = "credential"
    DATE_EVENT_MARK = "date event mark"
    DEVICE_NAME = "device name"
    DISPLAY_NAME = "display name"
    DOCUMENT = "document"
    DOCUMENT_TAG = "document tag"
    DOCUMENT_TYPE = "document type"
    DOCUMENT_TYPE_GROUP = "document type group"
    DOCUMENT_VERSION = "document version"
    EXTERNAL_IDENTITY = "external identity"
    FACT = "fact"
    FIELD = "field"
    FILE = "file"
    IDENTIFIER = "identifier"
    IDENTITY_PROVIDER = "identity provider"
    INSTANCE = "instance"
    ISSUER = "issuer"
    JOB = "job"
    KNOWN_DEVICE = "known device"
    LENS = "lens"
    LENS_NAME = "lens name"
    LOGIN_FAILURES = "login failures"
    LOGO_OF_CONTACT = "logo of contact"
    MAIL_RECORD = "mail record"
    MAIL_RULE = "mail rule"
    MAILBOX = "mailbox"
    INTAKE_FOLDER = "intake folder"
    FOLDER_RULE = "folder rule"
    FOLDER_RECORD = "folder record"
    MEDIA_TYPE = "media type"
    NAME = "name"
    OBJECT = "object"
    ORIGINAL = "original"
    ORIGINAL_FILENAME = "original filename"
    PAGE = "page"
    PERSONAL_SPACE_OF_USER = "personal space of user"
    PREVIEW = "preview"
    PROFILE = "profile"
    PROPOSAL = "proposal"
    PROPOSED_NAME = "proposed name"
    PUSH_DEVICE = "push device"
    PUSH_PREFERENCES = "push preferences"
    RELATION = "relation"
    ROLE = "role"
    ROLE_NAME = "role name"
    RULE = "rule"
    RULE_APPLICATION = "rule application"
    RULE_DATE_MARK = "rule date mark"
    RULE_NAME = "rule name"
    RULE_VERSION = "rule version"
    SESSION = "session"
    SPACE = "space"
    SPACE_NAME = "space name"
    SUBJECT = "subject"
    TAG = "tag"
    TASK = "task"
    TITLE = "title"
    TOKEN_NAME = "token name"
    TOPIC = "topic"
    USER = "user"
    USERNAME = "username"
    VERSION = "version"
    WEBHOOK = "webhook"
    WEBHOOK_DELIVERY = "webhook delivery"
    WEBHOOK_NAME = "webhook name"
    # A step of a mail rule on a mail on the server (`mail.MailAction`).
    MAIL_STEP_READ = "mail_step:read"
    MAIL_STEP_UNREAD = "mail_step:unread"
    MAIL_STEP_FLAG = "mail_step:flag"
    MAIL_STEP_UNFLAG = "mail_step:unflag"
    MAIL_STEP_ADD_KEYWORD = "mail_step:add_keyword"
    MAIL_STEP_REMOVE_KEYWORD = "mail_step:remove_keyword"
    MAIL_STEP_MOVE = "mail_step:move"
    MAIL_STEP_TRASH = "mail_step:trash"


class Action(StrEnum):
    """What only some may do (`ADMINS_ONLY`, `EDITORS_ONLY`, `ADMINS_CANNOT`): the parameter
    of the kind `action`, written in English as `ACTIONS` has it."""

    MANAGE_USERS = "manage_users"
    MANAGE_ROLES = "manage_roles"
    SET_INTAKE_FILES = "set_intake_files"
    WORK_OPEN_IDENTIFIERS = "work_open_identifiers"
    EVALUATE_HOLDERS = "evaluate_holders"
    SEE_ALL_INBOXES = "see_all_inboxes"
    COUNT_ALL_DOCUMENTS = "count_all_documents"
    LIST_ALL_DOCUMENTS = "list_all_documents"
    SEARCH_ALL_DOCUMENTS = "search_all_documents"
    LIST_ALL_RULES = "list_all_rules"
    LIST_ALL_SPACES = "list_all_spaces"
    MAKE_GLOBAL_RULES = "make_global_rules"
    CHANGE_GLOBAL_RULES = "change_global_rules"
    MAKE_SPACE_RULES = "make_space_rules"
    CHANGE_UNCONFIRMED = "change_unconfirmed"
    GIVE_UPLOAD_METADATA = "give_upload_metadata"
    UPLOAD_FOR_OTHERS = "upload_for_others"
    UPLOAD_AS_MIGRATION = "upload_as_migration"
    CONTROL_PROCESSING = "control_processing"
    READ_PROCESSING_LOG = "read_processing_log"
    READ_EXCHANGES = "read_exchanges"
    REVIEW_DOCUMENT = "review_document"
    MOVE_DOCUMENT = "move_document"
    RESUBMIT_DOCUMENT = "resubmit_document"
    HIDE_DOCUMENT = "hide_document"
    CHANGE_DOCUMENT = "change_document"
    DECIDE_FACTS = "decide_facts"
    RELATE_DOCUMENTS = "relate_documents"
    DELETE_DOCUMENT = "delete_document"
    RESTORE_DOCUMENT = "restore_document"
    PURGE_DOCUMENT = "purge_document"
    EDIT_PAGES = "edit_pages"
    RESET_OWN_PASSWORD = "reset_own_password"
    TURN_OFF_OWN_TOTP = "turn_off_own_totp"
    REMOVE_OWN_LINK = "remove_own_link"


ACTIONS: Mapping[Action, str] = {
    Action.MANAGE_USERS: "manage users",
    Action.MANAGE_ROLES: "manage roles",
    Action.SET_INTAKE_FILES: "decide where an intake folder is and what becomes of its files",
    Action.WORK_OPEN_IDENTIFIERS: "work through the open identifiers of all documents",
    Action.EVALUATE_HOLDERS: "evaluate the holders of identifiers over all documents",
    Action.SEE_ALL_INBOXES: "see the inboxes of all users",
    Action.COUNT_ALL_DOCUMENTS: "count the documents of all users",
    Action.LIST_ALL_DOCUMENTS: "list the documents of all users",
    Action.SEARCH_ALL_DOCUMENTS: "search the documents of all users",
    Action.LIST_ALL_RULES: "list the rules of all users",
    Action.LIST_ALL_SPACES: "list every user's spaces",
    Action.MAKE_GLOBAL_RULES: "make global rules",
    Action.CHANGE_GLOBAL_RULES: "change global rules",
    Action.MAKE_SPACE_RULES: "make the rules of this space",
    Action.CHANGE_UNCONFIRMED: "change a document without confirming it",
    Action.GIVE_UPLOAD_METADATA: "give metadata with an upload",
    Action.UPLOAD_FOR_OTHERS: "upload on behalf of another user",
    Action.UPLOAD_AS_MIGRATION: "upload through the channel 'migration'",
    Action.CONTROL_PROCESSING: "control the processing of this document",
    Action.READ_PROCESSING_LOG: "read the processing log of this document",
    Action.READ_EXCHANGES: "read the model exchanges of this document",
    Action.REVIEW_DOCUMENT: "review this document",
    Action.MOVE_DOCUMENT: "move this document",
    Action.CHANGE_DOCUMENT: "change this document",
    Action.DECIDE_FACTS: "decide the facts of this document",
    Action.RELATE_DOCUMENTS: "relate this document to another",
    Action.DELETE_DOCUMENT: "delete this document",
    Action.RESUBMIT_DOCUMENT: "set the resubmission of this document",
    Action.HIDE_DOCUMENT: "hide or show this document",
    Action.RESTORE_DOCUMENT: "restore this document",
    Action.PURGE_DOCUMENT: "delete a document in the trash for good",
    Action.EDIT_PAGES: "edit the pages of this document",
    Action.RESET_OWN_PASSWORD: "reset their own password here",
    Action.TURN_OFF_OWN_TOTP: "turn off their own TOTP here",
    Action.REMOVE_OWN_LINK: "remove their own link to the identity provider here",
}


KINDS: Mapping[str, str] = {
    "": "text",
    "number": "number",
    "percent": "percent",
    "date": "date",
    "value": "value",
    "or": "names",
    "fields": "fields",
    "rule_values": "rule_values",
    "path": "path",
    "reason": "reason",
    "list": "list",
    "nodes": "nodes",
    "thing": "thing",
    "action": "action",
    "field_type": "field_type",
    "identifier_kind": "identifier_kind",
    "period": "period",
    "right": "right",
    "model_call": "model_call",
    "bytes": "bytes",
    "media_types": "media_types",
}
"""The kinds a template may give a parameter (after its colon; none: text), by the name the
catalog gives them: `number` a number, `percent` a fraction from 0 to 1, `date` a day in ISO
8601, `value` a field's value as a reason shows it (a string, true or false for yes or no, null
for none; a number, an amount, a date and a period as `{"type", "value", "text"}`: the data type,
the value in the JSON form of fields for the client to write in its language, and its English
text), `names` a list of names, `fields` a list of check fields (`contact`, `field:<id>`,
...), `rule_values` a list of `{"rule": name, "value": value}` (what each rule sets), `path`
a list of names one after the other (spaces a document went through), `reason` another reason
(`Reason.to_json`), `list` a list of names, quoted and joined by commas, `nodes` a list of
nodes of the pipeline (`ocr`, ...), `thing` what something is, as an English noun (`document
type`, `title`), `action` one of `Action` (what only some may do), `field_type` a field's data
type (`amount`), `identifier_kind` a kind of identifier or fact (`invoice_number`), `period` its
first and last day in ISO 8601 (`2026-01-01/2026-03-31`), `right` a right (`manage:contacts`),
`model_call` a request to the language model (`propose`), `bytes` a size in bytes, `media_types` a
list of media types (`application/pdf`). A client writes each in its words: what is a code, a size
or a day has a kind, text is only what stands as it is (a name, a value read, a path)."""


class _Formatter(string.Formatter):
    def format_field(self, value: object, format_spec: str) -> str:
        match format_spec:
            case "percent":
                return format(value, ".0%")
            case "value":
                return _value(value)
            case "or":
                return " or ".join(f"'{item}'" for item in _items(value))
            case "fields":
                return ", ".join(str(item) for item in _items(value))
            case "rule_values":
                return ", ".join(
                    f"'{item.get('rule')}': {_value(item.get('value'))}"
                    for item in _items(value)
                    if isinstance(item, dict)
                )
            case "path":
                return " → ".join(str(item) for item in _items(value))
            case "list" | "media_types":
                return ", ".join(f"'{item}'" for item in _items(value))
            case "bytes":
                return f"{value} bytes"
            case "nodes":
                return ", ".join(str(item) for item in _items(value))
            case "action":
                try:
                    return ACTIONS[Action(str(value))]
                except ValueError:
                    return str(value)
            case "field_type":
                return _FIELD_TYPES.get(str(value), str(value))
            case "identifier_kind":
                return str(value).replace("_", " ")
            case "reason":
                try:
                    return Reason.from_json(value).text  # type: ignore[arg-type]
                except ValidationError:
                    return str(value)
        return str(value)


_FIELD_TYPES = {
    "text": "text",
    "number": "a number",
    "amount": "an amount",
    "date": "a date",
    "boolean": "yes or no",
    "choice": "one of the choices",
    "link": "a link",
    "period": "a period",
}
"""A field's data type as a reason writes it (`FieldType`)."""


def _items(value: object) -> list[object]:
    return list(value) if isinstance(value, list | tuple) else [value]


def typed_value(type: str, value: JsonValue, text: str) -> JsonValue:
    """A field's value for a reason's `value` parameter that a client writes in its language:
    its data type (`number`, `amount`, `date`, `period`), the value in the JSON form of fields
    (`fields.field_to_json`) and `text`, how the English reason writes it."""
    return {"type": type, "value": value, "text": text}


def _value(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        # A value with its type (`typed_value`): its English text.
        return str(value.get("text"))
    return str(value)


_FORMATTER = _Formatter()


def _parameters(template: str) -> dict[str, str]:
    """The parameters of `template` with their kinds."""
    found: dict[str, str] = {}
    for _, name, spec, _ in _FORMATTER.parse(template):
        if name is not None:
            found[name] = KINDS[spec or ""]
    return found


PARAMETERS: Mapping[ReasonCode, Mapping[str, str]] = {
    code: _parameters(template) for code, template in TEMPLATES.items()
}


def catalog() -> dict[str, dict[str, str]]:
    """The codes with their parameters and kinds, as the OpenAPI document lists them."""
    return {code.value: dict(PARAMETERS[code]) for code in ReasonCode}


@dataclass(frozen=True)
class Reason:
    """A reason with its code: `params` are exactly the template's parameters; `subject` the
    name of the custom field it is about, `rule` the name of the rule it comes from, `field`
    the built-in check field (`contact`, ...) a node's reason is about."""

    code: ReasonCode
    params: Mapping[str, JsonValue] = field(default_factory=dict)
    subject: str | None = None
    rule: str | None = None
    field: str | None = None

    def __post_init__(self) -> None:
        expected = PARAMETERS[self.code].keys()
        if set(self.params) != set(expected):
            raise ValidationError(
                f"reason {self.code}: parameters {sorted(self.params)}, expected {sorted(expected)}"
            )

    def __hash__(self) -> int:
        params = json.dumps(self.params, sort_keys=True, ensure_ascii=False, default=str)
        return hash((self.code, params, self.subject, self.rule, self.field))

    @property
    def text(self) -> str:
        """In English, as the API and the log give it."""
        text = _FORMATTER.vformat(TEMPLATES[self.code], (), dict(self.params))
        if self.subject is not None:
            text = f"'{self.subject}': {text}"
        if self.rule is not None:
            text = f"rule '{self.rule}': {text}"
        if self.field is not None:
            text = f"{self.field}: {text}"
        return text

    def about(self, subject: str) -> Self:
        return replace(self, subject=subject)

    def by_rule(self, rule: str) -> Self:
        return replace(self, rule=rule)

    def for_field(self, field: str) -> Self:
        return replace(self, field=field)

    def to_json(self) -> JsonObject:
        data: JsonObject = {"code": self.code.value, "params": dict(self.params)}
        if self.subject is not None:
            data["subject"] = self.subject
        if self.rule is not None:
            data["rule"] = self.rule
        if self.field is not None:
            data["field"] = self.field
        return data

    @classmethod
    def from_json(cls, data: JsonValue) -> Self:
        """ValidationError for an unknown code (written by a newer version) or parameters that
        do not fit."""
        found = as_object(data)
        if found is None:
            raise ValidationError(f"invalid reason {data!r}")
        try:
            code = ReasonCode(str(found.get("code")))
        except ValueError:
            raise ValidationError(f"unknown reason code {found.get('code')!r}") from None
        return cls(
            code,
            dict(as_object(found.get("params")) or {}),
            subject=as_text(found.get("subject")),
            rule=as_text(found.get("rule")),
            field=as_text(found.get("field")),
        )


def because(code: ReasonCode, /, **params: object) -> Reason:
    """The reason `code` with `params` (JSON values; a tuple becomes a list)."""
    return Reason(code, {name: _json(value) for name, value in params.items()})


def _json(value: object) -> JsonValue:
    match value:
        case None | bool() | int() | float() | str():
            return value
        case list() | tuple():
            return [_json(item) for item in value]
        case dict():
            return {str(key): _json(item) for key, item in value.items()}
    raise TypeError(f"a reason's parameter is no JSON value: {value!r}")


def written(text: str) -> Reason:
    """A reason as written (`TEXT`)."""
    return Reason(ReasonCode.TEXT, {"text": text})


def text_of(reasons: Iterable[Reason]) -> str | None:
    """The reasons in English, joined by "; "; None without any."""
    return "; ".join(reason.text for reason in reasons) or None


def reasons_to_json(reasons: Iterable[Reason]) -> list[JsonValue]:
    return [reason.to_json() for reason in reasons]


def read_reason(value: JsonValue, text: str | None = None) -> Reason:
    """A stored reason. One this version cannot read (a code of a newer version, parameters
    that do not fit) stays a reason, for what hangs on it: as written in `text`, the English
    stored next to it, or else one that names its code, still with its subject, rule and field."""
    try:
        return Reason.from_json(value)
    except ValidationError:
        if text:
            return written(text)
    found = as_object(value) or {}
    return replace(
        written(f"a reason this version of Lekto cannot read: {found.get('code')}"),
        subject=as_text(found.get("subject")),
        rule=as_text(found.get("rule")),
        field=as_text(found.get("field")),
    )


def reasons_from_json(data: JsonValue, text: str | None) -> tuple[Reason, ...]:
    """The reasons stored next to their English `text`: as written where there are none (stored
    before reasons had codes) or they cannot be read (a code of a newer version)."""
    if isinstance(data, list):
        try:
            return tuple(Reason.from_json(item) for item in data)
        except ValidationError:
            pass
    return () if not text else (written(text),)
