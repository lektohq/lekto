/**
 * Reasons the API gives with a code (a check's, a rule note's), in the user's
 * language. Every code has its message `reason_<code>`; a code without one fails `pnpm check`,
 * a message whose placeholders the API does not give fails a test (`x-reasons` of the OpenAPI
 * document). A code this UI does not know yet (a tab open over an update) shows the API's English
 * text where that stands beside it, else the code.
 */
import type { components } from '#lib/api/schema.ts';
import { fieldLabel } from '#lib/describe.ts';
import { fieldTypeLabel, isFieldType, isMoney, isPeriod } from '#lib/fields.ts';
import { fileSize } from '#lib/file-passport.ts';
import { kindLabel } from '#lib/identifiers.ts';
import { fileTypeLabel } from '#lib/intake.ts';
import { isIsoDay } from '#lib/dates.ts';
import {
	formatDate,
	formatDecimal,
	formatList,
	formatMoney,
	formatNumber,
	formatPercent,
	quoted
} from '#lib/i18n.ts';
import { writePeriod } from '#lib/periods.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { modelCallLabel } from '#lib/model-calls.ts';
import { NODE_LABELS } from '#lib/node-labels.ts';
import { m } from '#lib/paraglide/messages.js';
import { rightLabel } from '#lib/right-labels.ts';
import { own } from '#lib/utils.ts';

export type Reason = components['schemas']['ReasonOut'];
export type ReasonCode = components['schemas']['ReasonCode'];

/** How the API writes a parameter (`x-reasons`); a parameter without one is text. */
export type ReasonKind =
	| 'number'
	| 'percent'
	| 'date'
	| 'value'
	| 'names'
	| 'fields'
	| 'rule_values'
	| 'path'
	| 'reason'
	| 'list'
	| 'nodes'
	| 'thing'
	| 'action'
	| 'field_type'
	| 'identifier_kind'
	| 'period'
	| 'right'
	| 'model_call'
	| 'bytes'
	| 'media_types';

/** A message of `#lib/paraglide/messages.js`, whatever it takes. */
type Message = (inputs: never) => string;

export interface ReasonEntry {
	message: (inputs: Record<string, string>) => string;
	kinds: Readonly<Record<string, ReasonKind>>;
}

export interface ReasonOptions {
	/** The name of a check field (`contact`, `field:<id>`) for the kind `fields`. */
	field?: (name: string) => string;
}

function entry(message: Message, kinds: Record<string, ReasonKind> = {}): ReasonEntry {
	return { message: message as (inputs: Record<string, string>) => string, kinds };
}

/** Every code but `text` and `error`, which show what they hold as it is. */
export const REASONS: Record<Exclude<ReasonCode, 'text' | 'error'>, ReasonEntry> = {
	signals_disagree: entry(m.reason_signals_disagree, { names: 'names' }),
	only_suggested: entry(m.reason_only_suggested),
	one_signal_only: entry(m.reason_one_signal_only),
	only_identifier: entry(m.reason_only_identifier),
	contact_is_recipient: entry(m.reason_contact_is_recipient),
	contact_identifiers_several: entry(m.reason_contact_identifiers_several),
	contact_identifier_of_other: entry(m.reason_contact_identifier_of_other),
	contact_new_proposed: entry(m.reason_contact_new_proposed),
	contact_none: entry(m.reason_contact_none),
	contact_none_no_model: entry(m.reason_contact_none_no_model),
	contact_not_in_text: entry(m.reason_contact_not_in_text),
	sender_not_a_contact: entry(m.reason_sender_not_a_contact),
	sender_matches_several: entry(m.reason_sender_matches_several),
	sender_only_similar: entry(m.reason_sender_only_similar),
	type_new_proposed: entry(m.reason_type_new_proposed),
	type_none: entry(m.reason_type_none),
	topic_without_contact: entry(m.reason_topic_without_contact),
	topic_none: entry(m.reason_topic_none),
	topic_contact_suggested: entry(m.reason_topic_contact_suggested),
	space_chosen_by_person: entry(m.reason_space_chosen_by_person),
	space_named_unseen: entry(m.reason_space_named_unseen),
	space_stays_for_named: entry(m.reason_space_stays_for_named),
	space_shows_more: entry(m.reason_space_shows_more),
	space_hand_over: entry(m.reason_space_hand_over),
	space_uploader_unseen: entry(m.reason_space_uploader_unseen),
	space_other: entry(m.reason_space_other),
	spaces_disagree: entry(m.reason_spaces_disagree),
	date_none: entry(m.reason_date_none),
	date_none_from_model: entry(m.reason_date_none_from_model, { why: 'reason' }),
	not_a_date: entry(m.reason_not_a_date),
	date_implausible: entry(m.reason_date_implausible, { date: 'date' }),
	same_as_document_date: entry(m.reason_same_as_document_date),
	not_a_period: entry(m.reason_not_a_period),
	period_implausible: entry(m.reason_period_implausible, { period: 'period' }),
	period_no_year: entry(m.reason_period_no_year),
	period_in_words: entry(m.reason_period_in_words),
	same_day_as_document_date: entry(m.reason_same_day_as_document_date),
	field_set_by_hand: entry(m.reason_field_set_by_hand),
	field_by_hand_missing: entry(m.reason_field_by_hand_missing),
	field_not_found: entry(m.reason_field_not_found),
	field_not_read_no_model: entry(m.reason_field_not_read_no_model),
	value_invalid: entry(m.reason_value_invalid, { type: 'field_type' }),
	quote_not_in_text: entry(m.reason_quote_not_in_text),
	quote_missing: entry(m.reason_quote_missing),
	quote_without_value: entry(m.reason_quote_without_value),
	quote_too_short: entry(m.reason_quote_too_short),
	date_not_in_text: entry(m.reason_date_not_in_text),
	period_not_in_text: entry(m.reason_period_not_in_text),
	amount_not_in_text: entry(m.reason_amount_not_in_text),
	currency_not_in_text: entry(m.reason_currency_not_in_text),
	number_not_in_text: entry(m.reason_number_not_in_text),
	link_not_in_text: entry(m.reason_link_not_in_text),
	text_not_in_text: entry(m.reason_text_not_in_text),
	value_read_unsure: entry(m.reason_value_read_unsure, { unsure: 'number' }),
	label_apart: entry(m.reason_label_apart),
	page_poorly_read: entry(m.reason_page_poorly_read, { page: 'number', share: 'percent' }),
	page_poorly_read_content: entry(m.reason_page_poorly_read_content, {
		page: 'number',
		share: 'percent'
	}),
	surroundings_poorly_read: entry(m.reason_surroundings_poorly_read, {
		unsure: 'number',
		words: 'number'
	}),
	source_lacks_contact: entry(m.reason_source_lacks_contact),
	source_lacks_document_type: entry(m.reason_source_lacks_document_type),
	source_lacks_document_date: entry(m.reason_source_lacks_document_date),
	paperless_user_review: entry(m.reason_paperless_user_review),
	paperless_correspondent_review: entry(m.reason_paperless_correspondent_review),
	paperless_document_type_review: entry(m.reason_paperless_document_type_review),
	paperless_tag_review: entry(m.reason_paperless_tag_review),
	paperless_custom_field_review: entry(m.reason_paperless_custom_field_review),
	paperless_storage_path_review: entry(m.reason_paperless_storage_path_review),
	paperless_asn_review: entry(m.reason_paperless_asn_review),
	field_does_not_apply: entry(m.reason_field_does_not_apply),
	field_gone: entry(m.reason_field_gone),
	contact_gone: entry(m.reason_contact_gone),
	document_type_gone: entry(m.reason_document_type_gone),
	topic_gone: entry(m.reason_topic_gone),
	tag_gone: entry(m.reason_tag_gone),
	space_gone: entry(m.reason_space_gone),
	tag_is_group: entry(m.reason_tag_is_group),
	rule_other_space: entry(m.reason_rule_other_space),
	space_no_right_any_more: entry(m.reason_space_no_right_any_more),
	space_no_right: entry(m.reason_space_no_right),
	space_widens_unconfirmed: entry(m.reason_space_widens_unconfirmed, { fields: 'fields' }),
	space_widens_needs_confirmed: entry(m.reason_space_widens_needs_confirmed, { fields: 'fields' }),
	review_on_arrival_only: entry(m.reason_review_on_arrival_only),
	review_confirmed: entry(m.reason_review_confirmed),
	rules_disagree: entry(m.reason_rules_disagree, { values: 'rule_values' }),
	value_other_not_accepted: entry(m.reason_value_other_not_accepted, { value: 'value' }),
	person_decided_field: entry(m.reason_person_decided_field),
	rule_value_on_unconfirmed: entry(m.reason_rule_value_on_unconfirmed, { value: 'value' }),
	model_value_other: entry(m.reason_model_value_other, { value: 'value' }),
	rules_value_on_unconfirmed: entry(m.reason_rules_value_on_unconfirmed, { value: 'value' }),
	rules_model_value_other: entry(m.reason_rules_model_value_other, { value: 'value' }),
	topic_person_chose: entry(m.reason_topic_person_chose),
	topic_no_contact: entry(m.reason_topic_no_contact),
	topic_not_enabled: entry(m.reason_topic_not_enabled),
	tag_added_and_removed: entry(m.reason_tag_added_and_removed),
	tag_removed_by_person: entry(m.reason_tag_removed_by_person),
	tag_set_by_person: entry(m.reason_tag_set_by_person),
	tag_above_kept: entry(m.reason_tag_above_kept),
	title_empty: entry(m.reason_title_empty),
	title_yields: entry(m.reason_title_yields),
	value_empty: entry(m.reason_value_empty),
	template_missing_value: entry(m.reason_template_missing_value),
	template_unreadable: entry(m.reason_template_unreadable, { type: 'field_type' }),
	node_attempts_exhausted: entry(m.reason_node_attempts_exhausted, { attempts: 'number' }),
	node_crashed: entry(m.reason_node_crashed),
	file_not_pdf_or_image: entry(m.reason_file_not_pdf_or_image),
	file_damaged: entry(m.reason_file_damaged),
	file_not_processable: entry(m.reason_file_not_processable),
	pdf_encrypted: entry(m.reason_pdf_encrypted),
	pdf_unreadable: entry(m.reason_pdf_unreadable),
	pdf_unreadable_detail: entry(m.reason_pdf_unreadable_detail),
	pdf_too_complex: entry(m.reason_pdf_too_complex),
	mail_too_complex: entry(m.reason_mail_too_complex),
	image_unreadable: entry(m.reason_image_unreadable),
	image_unreadable_detail: entry(m.reason_image_unreadable_detail),
	image_too_large: entry(m.reason_image_too_large, { pixels: 'number', max: 'number' }),
	document_no_pages: entry(m.reason_document_no_pages),
	document_too_many_pages: entry(m.reason_document_too_many_pages, {
		pages: 'number',
		max: 'number'
	}),
	edit_too_many_pages: entry(m.reason_edit_too_many_pages, {
		pages: 'number',
		max: 'number'
	}),
	preview_too_many_pages: entry(m.reason_preview_too_many_pages, {
		pages: 'number',
		max: 'number'
	}),
	ocr_failed: entry(m.reason_ocr_failed, { problem: 'reason' }),
	text_unreadable: entry(m.reason_text_unreadable),
	glyphs_repaired: entry(m.reason_glyphs_repaired, { count: 'number' }),
	glyphs_unrepaired: entry(m.reason_glyphs_unrepaired, { count: 'number' }),
	signature_dropped: entry(m.reason_signature_dropped),
	colours_converted: entry(m.reason_colours_converted),
	not_pdfa: entry(m.reason_not_pdfa),
	archive_not_pdfa: entry(m.reason_archive_not_pdfa),
	vision_read: entry(m.reason_vision_read),
	vision_read_primary: entry(m.reason_vision_read_primary),
	vision_read_no_text: entry(m.reason_vision_read_no_text),
	vision_read_poor: entry(m.reason_vision_read_poor),
	vision_failed: entry(m.reason_vision_failed),
	vision_disputed: entry(m.reason_vision_disputed, { numbers: 'number' }),
	vision_omitted: entry(m.reason_vision_omitted, { numbers: 'number' }),
	vision_not_configured: entry(m.reason_vision_not_configured),
	no_text: entry(m.reason_no_text),
	only_separator_sheets: entry(m.reason_only_separator_sheets),
	answer_unfit: entry(m.reason_answer_unfit),
	page_images_refused: entry(m.reason_page_images_refused),
	nothing_recognised: entry(m.reason_nothing_recognised),
	master_data_changed: entry(m.reason_master_data_changed),
	metadata_unfit: entry(m.reason_metadata_unfit),
	taken_over: entry(m.reason_taken_over),
	space_changed_meanwhile: entry(m.reason_space_changed_meanwhile),
	rules_back_and_forth: entry(m.reason_rules_back_and_forth, { spaces: 'path' }),
	rules_change_unfit: entry(m.reason_rules_change_unfit),
	signal_did_not_run: entry(m.reason_signal_did_not_run),
	no_language_model: entry(m.reason_no_language_model),
	no_document_text: entry(m.reason_no_document_text),
	no_classifier: entry(m.reason_no_classifier),
	classifier_unusable: entry(m.reason_classifier_unusable),
	classifier_untrained: entry(m.reason_classifier_untrained),
	neighbours_off: entry(m.reason_neighbours_off),
	no_embedding_index: entry(m.reason_no_embedding_index),
	text_not_embedded: entry(m.reason_text_not_embedded),
	vector_misfit: entry(m.reason_vector_misfit),
	no_uploader: entry(m.reason_no_uploader),
	index_unavailable: entry(m.reason_index_unavailable),
	no_similar: entry(m.reason_no_similar),
	input_missing: entry(m.reason_input_missing),
	input_too_short: entry(m.reason_input_too_short, { min: 'number' }),
	input_too_long: entry(m.reason_input_too_long, { max: 'number' }),
	input_too_few: entry(m.reason_input_too_few, { min: 'number' }),
	input_too_many: entry(m.reason_input_too_many, { max: 'number' }),
	input_too_small: entry(m.reason_input_too_small, { min: 'number' }),
	input_above: entry(m.reason_input_above, { min: 'number' }),
	input_too_large: entry(m.reason_input_too_large, { max: 'number' }),
	input_below: entry(m.reason_input_below, { max: 'number' }),
	input_choice: entry(m.reason_input_choice),
	input_not_id: entry(m.reason_input_not_id),
	input_not_date: entry(m.reason_input_not_date),
	input_not_datetime: entry(m.reason_input_not_datetime),
	input_not_number: entry(m.reason_input_not_number),
	input_not_integer: entry(m.reason_input_not_integer),
	input_not_boolean: entry(m.reason_input_not_boolean),
	input_not_text: entry(m.reason_input_not_text),
	input_not_list: entry(m.reason_input_not_list),
	input_not_object: entry(m.reason_input_not_object),
	input_unknown: entry(m.reason_input_unknown),
	input_pattern: entry(m.reason_input_pattern),
	input_invalid: entry(m.reason_input_invalid),
	cursor_invalid: entry(m.reason_cursor_invalid),
	body_too_large: entry(m.reason_body_too_large, { max: 'bytes' }),
	upload_too_large: entry(m.reason_upload_too_large, { max: 'bytes' }),
	file_empty: entry(m.reason_file_empty),
	file_type_unsupported: entry(m.reason_file_type_unsupported, { types: 'media_types' }),
	mail_pages_not_editable: entry(m.reason_mail_pages_not_editable),
	mail_file_not_replaceable: entry(m.reason_mail_file_not_replaceable),
	pages_changed_meanwhile: entry(m.reason_pages_changed_meanwhile),
	sign_in_as_json: entry(m.reason_sign_in_as_json),
	webhook_tests_too_many: entry(m.reason_webhook_tests_too_many, {
		max: 'number',
		seconds: 'number'
	}),
	in_use: entry(m.reason_in_use),
	name_taken: entry(m.reason_name_taken),
	topic_carried: entry(m.reason_topic_carried),
	contact_changed_meanwhile: entry(m.reason_contact_changed_meanwhile),
	choices_in_use: entry(m.reason_choices_in_use, { choices: 'list' }),
	values_outside_scope: entry(m.reason_values_outside_scope),
	title_pattern_uses_field: entry(m.reason_title_pattern_uses_field),
	type_has_values: entry(m.reason_type_has_values),
	tag_has_children: entry(m.reason_tag_has_children),
	tag_has_contacts: entry(m.reason_tag_has_contacts),
	tag_has_types: entry(m.reason_tag_has_types),
	topic_enabled_by: entry(m.reason_topic_enabled_by, { contacts: 'list' }),
	tag_used_by_rules: entry(m.reason_tag_used_by_rules, { rules: 'list' }),
	field_used_by_patterns: entry(m.reason_field_used_by_patterns, { types: 'list' }),
	field_used_by_rules: entry(m.reason_field_used_by_rules, { rules: 'list' }),
	field_used_by_template_fields: entry(m.reason_field_used_by_template_fields, { fields: 'list' }),
	type_used_by_template_fields: entry(m.reason_type_used_by_template_fields, { fields: 'list' }),
	field_is_template: entry(m.reason_field_is_template),
	field_set_by_rules: entry(m.reason_field_set_by_rules, { rules: 'list' }),
	template_field_needs_template: entry(m.reason_template_field_needs_template),
	template_only_for_template_fields: entry(m.reason_template_only_for_template_fields),
	template_fields_only: entry(m.reason_template_fields_only),
	template_fields_cycle: entry(m.reason_template_fields_cycle, { fields: 'list' }),
	template_field_missing: entry(m.reason_template_field_missing),
	template_field_failed: entry(m.reason_template_field_failed),
	field_used_by_webhooks: entry(m.reason_field_used_by_webhooks, { webhooks: 'list' }),
	field_used_by_retention: entry(m.reason_field_used_by_retention, { sources: 'list' }),
	field_key_taken: entry(m.reason_field_key_taken),
	identifier_of_person: entry(m.reason_identifier_of_person),
	identifier_of_contact: entry(m.reason_identifier_of_contact),
	profile_identifier_of_contact: entry(m.reason_profile_identifier_of_contact),
	name_of_contact: entry(m.reason_name_of_contact),
	name_too_close: entry(m.reason_name_too_close),
	logo_uploaded: entry(m.reason_logo_uploaded),
	logo_type: entry(m.reason_logo_type),
	logo_upload_type: entry(m.reason_logo_upload_type),
	training_needs_examples: entry(m.reason_training_needs_examples, {
		confirmed: 'number',
		needed: 'number'
	}),
	job_not_failed: entry(m.reason_job_not_failed),
	job_already_queued: entry(m.reason_job_already_queued),
	job_retry_in_document: entry(m.reason_job_retry_in_document),
	rule_follows_type: entry(m.reason_rule_follows_type),
	personal_space_undeletable: entry(m.reason_personal_space_undeletable),
	space_not_empty: entry(m.reason_space_not_empty),
	space_has_trash: entry(m.reason_space_has_trash),
	space_name_taken: entry(m.reason_space_name_taken),
	no_write_access_to_space: entry(m.reason_no_write_access_to_space),
	username_taken: entry(m.reason_username_taken),
	last_admin: entry(m.reason_last_admin),
	user_deletion_blocked: entry(m.reason_user_deletion_blocked, { spaces: 'list' }),
	user_deleted: entry(m.reason_user_deleted),
	user_not_deleted: entry(m.reason_user_not_deleted),
	display_name_taken: entry(m.reason_display_name_taken),
	username_of_other: entry(m.reason_username_of_other),
	lenses_limit: entry(m.reason_lenses_limit, { max: 'number' }),
	lens_condition_cycle: entry(m.reason_lens_condition_cycle),
	lens_condition_depth: entry(m.reason_lens_condition_depth, { max: 'number' }),
	lens_condition_words: entry(m.reason_lens_condition_words),
	lens_condition_breaks: entry(m.reason_lens_condition_breaks, { problem: 'reason' }),
	conditions_limit: entry(m.reason_conditions_limit, { max: 'number' }),
	conditions_too_long: entry(m.reason_conditions_too_long),
	rules_limit: entry(m.reason_rules_limit, { max: 'number' }),
	webhooks_limit: entry(m.reason_webhooks_limit, { max: 'number' }),
	model_call_taken: entry(m.reason_model_call_taken, { kind: 'model_call' }),
	model_call_admins: entry(m.reason_model_call_admins),
	model_call_without_public_url: entry(m.reason_model_call_without_public_url),
	open_fields: entry(m.reason_open_fields, { fields: 'fields' }),
	duplicate_of: entry(m.reason_duplicate_of),
	duplicate_of_version: entry(m.reason_duplicate_of_version, { version: 'number' }),
	new_version: entry(m.reason_new_version),
	new_version_differs: entry(m.reason_new_version_differs),
	duplicate_unseen: entry(m.reason_duplicate_unseen),
	file_in_trash: entry(m.reason_file_in_trash),
	file_in_trash_unseen: entry(m.reason_file_in_trash_unseen),
	in_trash: entry(m.reason_in_trash),
	not_in_trash: entry(m.reason_not_in_trash),
	resubmission_in_past: entry(m.reason_resubmission_in_past, { day: 'date' }),
	resubmission_not_due: entry(m.reason_resubmission_not_due),
	resubmission_by_person: entry(m.reason_resubmission_by_person),
	resubmission_without_base: entry(m.reason_resubmission_without_base),
	merged_into_trashed: entry(m.reason_merged_into_trashed),
	merged_into_trashed_unseen: entry(m.reason_merged_into_trashed_unseen),
	merged_into_uneditable: entry(m.reason_merged_into_uneditable),
	merged_into_uneditable_unseen: entry(m.reason_merged_into_uneditable_unseen),
	no_trashed_twin: entry(m.reason_no_trashed_twin),
	no_text_yet: entry(m.reason_no_text_yet),
	no_structure_yet: entry(m.reason_no_structure_yet),
	being_processed: entry(m.reason_being_processed),
	only_failed_retried: entry(m.reason_only_failed_retried),
	receive_not_repeatable: entry(m.reason_receive_not_repeatable),
	separate_not_repeatable: entry(m.reason_separate_not_repeatable),
	not_waiting_for_confirmation: entry(m.reason_not_waiting_for_confirmation),
	still_running: entry(m.reason_still_running, { nodes: 'nodes' }),
	no_text_to_extract: entry(m.reason_no_text_to_extract),
	no_vision_model: entry(m.reason_no_vision_model),
	cannot_skip: entry(m.reason_cannot_skip, { nodes: 'nodes' }),
	uncertain_before_filing: entry(m.reason_uncertain_before_filing),
	invalid_credentials: entry(m.reason_invalid_credentials),
	invalid_one_time_code: entry(m.reason_invalid_one_time_code),
	second_factor_required: entry(m.reason_second_factor_required),
	account_inactive: entry(m.reason_account_inactive),
	authentication_required: entry(m.reason_authentication_required),
	session_expired: entry(m.reason_session_expired),
	token_invalid: entry(m.reason_token_invalid),
	wrong_password: entry(m.reason_wrong_password),
	totp_already_on: entry(m.reason_totp_already_on),
	totp_needs_password: entry(m.reason_totp_needs_password),
	no_totp_setup: entry(m.reason_no_totp_setup),
	totp_off: entry(m.reason_totp_off),
	code_invalid: entry(m.reason_code_invalid),
	totp_secret_unreadable: entry(m.reason_totp_secret_unreadable),
	read_only_token: entry(m.reason_read_only_token),
	upload_only_token: entry(m.reason_upload_only_token),
	upload_only_token_fields: entry(m.reason_upload_only_token_fields, { fields: 'list' }),
	token_lacks_right: entry(m.reason_token_lacks_right, { right: 'right' }),
	token_rights_empty: entry(m.reason_token_rights_empty),
	token_admin_rights: entry(m.reason_token_admin_rights),
	token_right_not_held: entry(m.reason_token_right_not_held, { right: 'right' }),
	right_missing: entry(m.reason_right_missing, { right: 'right' }),
	role_right_invalid: entry(m.reason_role_right_invalid, { right: 'right' }),
	proposal_decided: entry(m.reason_proposal_decided),
	proposal_of_other_kind: entry(m.reason_proposal_of_other_kind),
	roles_from_provider: entry(m.reason_roles_from_provider),
	push_off: entry(m.reason_push_off),
	push_endpoint_refused: entry(m.reason_push_endpoint_refused),
	push_keys_invalid: entry(m.reason_push_keys_invalid),
	push_devices_limit: entry(m.reason_push_devices_limit, { max: 'number' }),
	csrf_missing: entry(m.reason_csrf_missing),
	session_needed: entry(m.reason_session_needed),
	oidc_mismatch: entry(m.reason_oidc_mismatch),
	oidc_relink: entry(m.reason_oidc_relink),
	oidc_linked_elsewhere: entry(m.reason_oidc_linked_elsewhere),
	oidc_no_account: entry(m.reason_oidc_no_account),
	oidc_password_first: entry(m.reason_oidc_password_first),
	not_found: entry(m.reason_not_found, { kind: 'thing' }),
	page_not_found: entry(m.reason_page_not_found, { page: 'number' }),
	version_not_found: entry(m.reason_version_not_found, { number: 'number' }),
	file_not_found: entry(m.reason_file_not_found, { file: 'thing' }),
	rule_version_not_found: entry(m.reason_rule_version_not_found, { number: 'number' }),
	name_empty: entry(m.reason_name_empty, { what: 'thing' }),
	name_too_long: entry(m.reason_name_too_long, { what: 'thing', max: 'number' }),
	admins_only: entry(m.reason_admins_only, { action: 'action' }),
	editors_only: entry(m.reason_editors_only, { action: 'action' }),
	admins_cannot: entry(m.reason_admins_cannot, { action: 'action' }),
	no_write_access_to_document: entry(m.reason_no_write_access_to_document),
	session_needed_create_user: entry(m.reason_session_needed_create_user),
	session_needed_role: entry(m.reason_session_needed_role),
	session_needed_profile: entry(m.reason_session_needed_profile),
	profile_own_only: entry(m.reason_profile_own_only),
	personal_space_describe: entry(m.reason_personal_space_describe),
	space_manage: entry(m.reason_space_manage),
	space_members_personal: entry(m.reason_space_members_personal),
	space_members: entry(m.reason_space_members),
	space_rule_apply: entry(m.reason_space_rule_apply),
	rule_apply_too_many: entry(m.reason_rule_apply_too_many, { max: 'number' }),
	rule_disabled_deleted: entry(m.reason_rule_disabled_deleted, { kind: 'thing' }),
	rule_disabled_personal_space: entry(m.reason_rule_disabled_personal_space),
	rule_disabled_choice: entry(m.reason_rule_disabled_choice),
	rule_fact_kind_gone: entry(m.reason_rule_fact_kind_gone),
	rule_fact_role_gone: entry(m.reason_rule_fact_role_gone),
	rule_template_fact_kind_gone: entry(m.reason_rule_template_fact_kind_gone),
	rule_conditions_dropped: entry(m.reason_rule_conditions_dropped),
	rule_webhook_gone: entry(m.reason_rule_webhook_gone),
	rule_webhook_unreadable: entry(m.reason_rule_webhook_unreadable),
	rule_notifies_non_member: entry(m.reason_rule_notifies_non_member),
	task_no_answer: entry(m.reason_task_no_answer),
	task_error: entry(m.reason_task_error),
	task_invalid: entry(m.reason_task_invalid),
	task_too_large: entry(m.reason_task_too_large, { limit: 'bytes' }),
	task_undelivered: entry(m.reason_task_undelivered),
	task_run_over: entry(m.reason_task_run_over),
	task_run_stopped: entry(m.reason_task_run_stopped),
	rule_asks_on_arrival: entry(m.reason_rule_asks_on_arrival),
	rule_asks_without_public_url: entry(m.reason_rule_asks_without_public_url),
	task_no_public_url: entry(m.reason_task_no_public_url),
	task_token_invalid: entry(m.reason_task_token_invalid),
	task_link_invalid: entry(m.reason_task_link_invalid),
	task_over: entry(m.reason_task_over),
	skip_changed_meanwhile: entry(m.reason_skip_changed_meanwhile),
	skip_not_available: entry(m.reason_skip_not_available),
	recommend_confirm: entry(m.reason_recommend_confirm, { count: 'number' }),
	recommend_confirm_named: entry(m.reason_recommend_confirm_named, { count: 'number' }),
	recommend_reject_foreign: entry(m.reason_recommend_reject_foreign, { count: 'number' }),
	recommend_reject_contacts: entry(m.reason_recommend_reject_contacts, { count: 'number' }),
	bulk_too_many: entry(m.reason_bulk_too_many, { max: 'number' }),
	bulk_search_too_wide: entry(m.reason_bulk_search_too_wide, { max: 'number' }),
	bulk_ids_and_filter: entry(m.reason_bulk_ids_and_filter),
	preset_yaml_unreadable: entry(m.reason_preset_yaml_unreadable, { line: 'number' }),
	preset_too_large: entry(m.reason_preset_too_large, { max: 'bytes' }),
	preset_too_many: entry(m.reason_preset_too_many, { max: 'number' }),
	preset_section_unknown: entry(m.reason_preset_section_unknown, { line: 'number' }),
	preset_name_missing: entry(m.reason_preset_name_missing, { line: 'number' }),
	preset_duplicate: entry(m.reason_preset_duplicate, { line: 'number', kind: 'thing' }),
	preset_setting_unknown: entry(m.reason_preset_setting_unknown, { line: 'number', kind: 'thing' }),
	preset_setting_unreadable: entry(m.reason_preset_setting_unreadable, { line: 'number' }),
	preset_unreadable: entry(m.reason_preset_unreadable, { line: 'number', kind: 'thing' }),
	preset_unassigned: entry(m.reason_preset_unassigned, { kind: 'thing' }),
	preset_webhook_url_missing: entry(m.reason_preset_webhook_url_missing),
	preset_refused: entry(m.reason_preset_refused, {
		line: 'number',
		kind: 'thing',
		problem: 'reason'
	}),
	preset_source_off: entry(m.reason_preset_source_off),
	preset_source_unreachable: entry(m.reason_preset_source_unreachable),
	preset_not_found: entry(m.reason_preset_not_found),
	not_iban: entry(m.reason_not_iban),
	not_customer_number: entry(m.reason_not_customer_number, { min: 'number', max: 'number' }),
	not_of_kind: entry(m.reason_not_of_kind, { kind: 'identifier_kind' }),
	fact_kind_unknown: entry(m.reason_fact_kind_unknown),
	fact_not_in_text: entry(m.reason_fact_not_in_text),
	relation_exists: entry(m.reason_relation_exists),
	relation_not_found: entry(m.reason_relation_not_found),
	relation_to_itself: entry(m.reason_relation_to_itself),
	fact_criterion_empty: entry(m.reason_fact_criterion_empty),
	ref_unknown: entry(m.reason_ref_unknown),
	fact_filter_of_person: entry(m.reason_fact_filter_of_person),
	field_filter_not_dated: entry(m.reason_field_filter_not_dated),
	rule_fact_of_person: entry(m.reason_rule_fact_of_person),
	fact_not_asked: entry(m.reason_fact_not_asked, { kind: 'identifier_kind' }),
	holder_not_listed: entry(m.reason_holder_not_listed),
	holder_kind_unknown: entry(m.reason_holder_kind_unknown),
	holder_name_not_near: entry(m.reason_holder_name_not_near),
	fact_of_a_person: entry(m.reason_fact_of_a_person),
	fact_not_found: entry(m.reason_fact_not_found, { kind: 'identifier_kind' }),
	fact_exists: entry(m.reason_fact_exists, { kind: 'identifier_kind' }),
	fact_of_person: entry(m.reason_fact_of_person),
	fact_not_at_contact: entry(m.reason_fact_not_at_contact, { kind: 'identifier_kind' }),
	not_personnel_number: entry(m.reason_not_personnel_number, {
		min: 'number',
		max: 'number'
	}),
	not_domain: entry(m.reason_not_domain),
	free_mail_domain: entry(m.reason_free_mail_domain),
	not_tax_id: entry(m.reason_not_tax_id),
	not_social_security_number: entry(m.reason_not_social_security_number),
	not_health_insurance_number: entry(m.reason_not_health_insurance_number),
	not_email_address: entry(m.reason_not_email_address),
	birth_date_too_early: entry(m.reason_birth_date_too_early, { date: 'date' }),
	birth_date_in_future: entry(m.reason_birth_date_in_future),
	person_too_many_aliases: entry(m.reason_person_too_many_aliases, { max: 'number' }),
	person_too_many_identifiers: entry(m.reason_person_too_many_identifiers, { max: 'number' }),
	display_name_is_alias: entry(m.reason_display_name_is_alias),
	too_many_groups: entry(m.reason_too_many_groups, { max: 'number' }),
	too_many_topics: entry(m.reason_too_many_topics, { max: 'number' }),
	too_many_streams: entry(m.reason_too_many_streams, { max: 'number' }),
	identifier_topic_not_enabled: entry(m.reason_identifier_topic_not_enabled),
	alias_is_name: entry(m.reason_alias_is_name),
	contact_too_many_aliases: entry(m.reason_contact_too_many_aliases, { max: 'number' }),
	contact_too_many_identifiers: entry(m.reason_contact_too_many_identifiers, { max: 'number' }),
	only_numbers_name_users: entry(m.reason_only_numbers_name_users),
	identifier_taken: entry(m.reason_identifier_taken),
	identifier_entered: entry(m.reason_identifier_entered),
	identifier_not_open: entry(m.reason_identifier_not_open),
	identifier_contact_unclear: entry(m.reason_identifier_contact_unclear),
	title_pattern_too_long: entry(m.reason_title_pattern_too_long, { max: 'number' }),
	description_too_long: entry(m.reason_description_too_long, { max: 'number' }),
	title_pattern_unknown: entry(m.reason_title_pattern_unknown),
	template_unknown_value: entry(m.reason_template_unknown_value),
	template_unknown_value_at: entry(m.reason_template_unknown_value_at, { known: 'list' }),
	tag_own_parent: entry(m.reason_tag_own_parent),
	groups_manual: entry(m.reason_groups_manual),
	closed_document_tags_only: entry(m.reason_closed_document_tags_only),
	tag_wrong_scope: entry(m.reason_tag_wrong_scope, { scope: 'thing', expected: 'thing' }),
	tag_parent_other_scope: entry(m.reason_tag_parent_other_scope),
	tag_under_own_child: entry(m.reason_tag_under_own_child),
	tag_too_deep: entry(m.reason_tag_too_deep, { max: 'number' }),
	field_global_required: entry(m.reason_field_global_required),
	field_typed_required: entry(m.reason_field_typed_required),
	field_required_own_types: entry(m.reason_field_required_own_types),
	choice_needs_choices: entry(m.reason_choice_needs_choices),
	choices_not_unique: entry(m.reason_choices_not_unique),
	only_choice_fields_choices: entry(m.reason_only_choice_fields_choices),
	field_needs_type: entry(m.reason_field_needs_type),
	field_is_global: entry(m.reason_field_is_global),
	field_only_this_type: entry(m.reason_field_only_this_type),
	field_not_for_type: entry(m.reason_field_not_for_type),
	field_value_refused: entry(m.reason_field_value_refused, { type: 'field_type' }),
	not_a_url: entry(m.reason_not_a_url),
	url_not_http: entry(m.reason_url_not_http),
	receipt_in_future: entry(m.reason_receipt_in_future),
	personal_space_name: entry(m.reason_personal_space_name),
	personal_space_editor: entry(m.reason_personal_space_editor),
	space_needs_editor: entry(m.reason_space_needs_editor),
	password_too_short: entry(m.reason_password_too_short, { min: 'number' }),
	password_too_long: entry(m.reason_password_too_long, { max: 'number' }),
	password_is_username: entry(m.reason_password_is_username),
	expiry_in_past: entry(m.reason_expiry_in_past),
	url_length: entry(m.reason_url_length, { max: 'number' }),
	url_spaces: entry(m.reason_url_spaces),
	url_invalid: entry(m.reason_url_invalid),
	url_scheme: entry(m.reason_url_scheme),
	url_no_host: entry(m.reason_url_no_host),
	url_credentials: entry(m.reason_url_credentials),
	url_fragment: entry(m.reason_url_fragment),
	webhook_private_admins: entry(m.reason_webhook_private_admins),
	webhook_private_none: entry(m.reason_webhook_private_none),
	header_name_invalid: entry(m.reason_header_name_invalid),
	header_reserved: entry(m.reason_header_reserved),
	header_value_invalid: entry(m.reason_header_value_invalid, { max: 'number' }),
	header_twice: entry(m.reason_header_twice),
	headers_limit: entry(m.reason_headers_limit, { max: 'number' }),
	header_value_missing: entry(m.reason_header_value_missing),
	icon_invalid: entry(m.reason_icon_invalid, { max: 'number' }),
	colour_invalid: entry(m.reason_colour_invalid),
	card_field_unknown: entry(m.reason_card_field_unknown),
	due_field_not_date: entry(m.reason_due_field_not_date),
	sort_field_invalid: entry(m.reason_sort_field_invalid),
	sum_field_invalid: entry(m.reason_sum_field_invalid),
	pattern_invalid: entry(m.reason_pattern_invalid),
	pattern_too_large: entry(m.reason_pattern_too_large, { max: 'number' }),
	search_no_embeddings: entry(m.reason_search_no_embeddings),
	search_embed_timeout: entry(m.reason_search_embed_timeout, { seconds: 'number' }),
	search_embed_failed: entry(m.reason_search_embed_failed),
	search_embed_dimensions: entry(m.reason_search_embed_dimensions, {
		got: 'number',
		wanted: 'number'
	}),
	search_index_unavailable: entry(m.reason_search_index_unavailable),
	search_not_configured: entry(m.reason_search_not_configured),
	classifier_not_configured: entry(m.reason_classifier_not_configured),
	mail_unreachable: entry(m.reason_mail_unreachable),
	mail_tls_failed: entry(m.reason_mail_tls_failed),
	mail_login_failed: entry(m.reason_mail_login_failed),
	mail_folder_missing: entry(m.reason_mail_folder_missing),
	mail_server_error: entry(m.reason_mail_server_error),
	mail_password_unreadable: entry(m.reason_mail_password_unreadable),
	mail_fetch_failed: entry(m.reason_mail_fetch_failed),
	mail_password_again: entry(m.reason_mail_password_again),
	mail_sign_in_first: entry(m.reason_mail_sign_in_first),
	mail_oauth_ended: entry(m.reason_mail_oauth_ended),
	mail_oauth_client_refused: entry(m.reason_mail_oauth_client_refused),
	mail_oauth_unreachable: entry(m.reason_mail_oauth_unreachable),
	mail_oauth_failed: entry(m.reason_mail_oauth_failed),
	mail_oauth_not_lasting: entry(m.reason_mail_oauth_not_lasting),
	mail_oauth_login_failed: entry(m.reason_mail_oauth_login_failed),
	mail_oauth_unsupported: entry(m.reason_mail_oauth_unsupported),
	mail_oauth_unreadable: entry(m.reason_mail_oauth_unreadable),
	mail_oauth_secret_again: entry(m.reason_mail_oauth_secret_again),
	mail_oauth_no_public_url: entry(m.reason_mail_oauth_no_public_url),
	mailbox_paused: entry(m.reason_mailbox_paused),
	mail_too_large: entry(m.reason_mail_too_large, { size: 'number', max: 'number' }),
	mail_attachments_left: entry(m.reason_mail_attachments_left, { count: 'number', max: 'number' }),
	mail_step_failed: entry(m.reason_mail_step_failed, { step: 'thing' }),
	mail_step_gone: entry(m.reason_mail_step_gone),
	mail_rule_person_gone: entry(m.reason_mail_rule_person_gone),
	mail_rule_space_unreachable: entry(m.reason_mail_rule_space_unreachable),
	mail_rule_type_gone: entry(m.reason_mail_rule_type_gone),
	mail_fallback_person_gone: entry(m.reason_mail_fallback_person_gone),
	webhook_headers_again: entry(m.reason_webhook_headers_again),
	webhook_failing: entry(m.reason_webhook_failing),
	webhook_template_fact_kind_gone: entry(m.reason_webhook_template_fact_kind_gone),
	delivery_webhook_off: entry(m.reason_delivery_webhook_off),
	delivery_owner_inactive: entry(m.reason_delivery_owner_inactive),
	delivery_document_unavailable: entry(m.reason_delivery_document_unavailable),
	delivery_owner_no_admin: entry(m.reason_delivery_owner_no_admin),
	delivery_webhook_deleted: entry(m.reason_delivery_webhook_deleted),
	delivery_secret_unusable: entry(m.reason_delivery_secret_unusable),
	mail_rule_unreadable: entry(m.reason_mail_rule_unreadable),
	folder_missing: entry(m.reason_folder_missing),
	folder_not_readable: entry(m.reason_folder_not_readable),
	folder_not_writable: entry(m.reason_folder_not_writable),
	folder_scan_failed: entry(m.reason_folder_scan_failed),
	folder_paused: entry(m.reason_folder_paused),
	folder_overlaps: entry(m.reason_folder_overlaps),
	folder_own_data: entry(m.reason_folder_own_data),
	folder_file_too_large: entry(m.reason_folder_file_too_large, { size: 'number', max: 'number' }),
	folder_file_failed: entry(m.reason_folder_file_failed),
	folder_after_failed: entry(m.reason_folder_after_failed),
	folder_file_gone: entry(m.reason_folder_file_gone),
	folder_file_unreadable: entry(m.reason_folder_file_unreadable),
	folder_io_failed: entry(m.reason_folder_io_failed),
	folder_link: entry(m.reason_folder_link),
	folder_rule_person_gone: entry(m.reason_folder_rule_person_gone),
	folder_rule_space_unreachable: entry(m.reason_folder_rule_space_unreachable),
	folder_rule_unreadable: entry(m.reason_folder_rule_unreadable),
	folder_fallback_person_gone: entry(m.reason_folder_fallback_person_gone)
};

/** The reasons that call the name the signals proposed new (`core/domain/verdict.py`). */
export const NEW_NAME_REASONS: ReadonlySet<ReasonCode> = new Set<ReasonCode>([
	'contact_new_proposed',
	'sender_not_a_contact',
	'type_new_proposed'
]);

/** The nouns the API names things by (the kind `thing`, the API's `Thing`), in the user's
 * language: every one of `x-things` (a test holds the two together). */
export const THINGS: Record<string, () => string> = {
	// A step of a mail rule on a mail on the server.
	'mail_step:read': m.mail_step_read,
	'mail_step:unread': m.mail_step_unread,
	'mail_step:flag': m.mail_step_flag,
	'mail_step:unflag': m.mail_step_unflag,
	'mail_step:add_keyword': m.mail_step_add_keyword,
	'mail_step:remove_keyword': m.mail_step_remove_keyword,
	'mail_step:move': m.mail_step_move,
	'mail_step:trash': m.mail_step_trash,
	document: m.thing_document,
	contact: m.thing_contact,
	'document type': m.thing_document_type,
	tag: m.thing_tag,
	field: m.thing_field,
	space: m.thing_space,
	user: m.thing_user,
	profile: m.thing_profile,
	rule: m.thing_rule,
	'rule version': m.thing_rule_version,
	'rule application': m.thing_rule_application,
	'rule date mark': m.thing_rule_date_mark,
	'date event mark': m.thing_date_event_mark,
	webhook: m.thing_webhook,
	'webhook delivery': m.thing_webhook_delivery,
	lens: m.thing_lens,
	job: m.thing_job,
	object: m.thing_object,
	credential: m.thing_credential,
	session: m.thing_session,
	'external identity': m.thing_external_identity,
	'classifier model': m.thing_classifier_model,
	'personal space of user': m.thing_personal_space_of_user,
	'logo of contact': m.thing_logo_of_contact,
	'identity provider': m.thing_identity_provider,
	original: m.thing_original,
	archive: m.thing_archive,
	preview: m.thing_preview,
	page: m.thing_page,
	name: m.thing_name,
	title: m.thing_title,
	'space name': m.thing_space_name,
	'webhook name': m.thing_webhook_name,
	username: m.thing_username,
	role: m.thing_role,
	'role name': m.thing_role_name,
	proposal: m.thing_proposal,
	'proposed name': m.thing_proposed_name,
	'token name': m.thing_token_name,
	'rule name': m.thing_rule_name,
	'lens name': m.thing_lens_name,
	'display name': m.thing_display_name,
	alias: m.thing_alias,
	choice: m.thing_choice,
	subject: m.thing_subject,
	issuer: m.thing_issuer,
	'original filename': m.thing_original_filename,
	'media type': m.thing_media_type,
	mailbox: m.thing_mailbox,
	'mail rule': m.thing_mail_rule,
	'intake folder': m.thing_intake_folder,
	'folder rule': m.thing_folder_rule,
	'folder record': m.thing_folder_record,
	'API token': m.thing_api_token,
	'push device': m.thing_push_device,
	'bulk operation': m.thing_bulk_operation,
	'document version': m.thing_document_version,
	'mail record': m.thing_mail_record,
	'push preferences': m.thing_push_preferences,
	'device name': m.thing_device_name,
	fact: m.thing_fact,
	file: m.thing_file,
	identifier: m.thing_identifier,
	relation: m.thing_relation,
	task: m.thing_task,
	version: m.thing_version,
	instance: m.thing_instance,
	'known device': m.thing_known_device,
	'login failures': m.thing_login_failures,
	'document tag': m.tag_kind_document,
	'contact group': m.tag_kind_contact,
	'document type group': m.tag_kind_type,
	topic: m.tag_kind_topic
};

/** What only some may do (the kind `action`, the API's `Action`), in the user's language. */
export const ACTIONS: Record<string, () => string> = {
	manage_users: m.action_manage_users,
	manage_roles: m.action_manage_roles,
	set_intake_files: m.action_set_intake_files,
	work_open_identifiers: m.action_work_open_identifiers,
	evaluate_holders: m.action_evaluate_holders,
	see_all_inboxes: m.action_see_all_inboxes,
	count_all_documents: m.action_count_all_documents,
	list_all_documents: m.action_list_all_documents,
	search_all_documents: m.action_search_all_documents,
	list_all_rules: m.action_list_all_rules,
	list_all_spaces: m.action_list_all_spaces,
	make_global_rules: m.action_make_global_rules,
	change_global_rules: m.action_change_global_rules,
	make_space_rules: m.action_make_space_rules,
	change_unconfirmed: m.action_change_unconfirmed,
	give_upload_metadata: m.action_give_upload_metadata,
	upload_for_others: m.action_upload_for_others,
	upload_as_migration: m.action_upload_as_migration,
	control_processing: m.action_control_processing,
	read_processing_log: m.action_read_processing_log,
	read_exchanges: m.action_read_exchanges,
	review_document: m.action_review_document,
	move_document: m.action_move_document,
	change_document: m.action_change_document,
	decide_facts: m.action_decide_facts,
	relate_documents: m.action_relate_documents,
	delete_document: m.action_delete_document,
	restore_document: m.action_restore_document,
	purge_document: m.action_purge_document,
	edit_pages: m.action_edit_pages,
	resubmit_document: m.action_resubmit_document,
	hide_document: m.action_hide_document,
	reset_own_password: m.action_reset_own_password,
	turn_off_own_totp: m.action_turn_off_own_totp,
	remove_own_link: m.action_remove_own_link
};

/** A value the API sends with its type (`typed_value` of the core): a number, an amount, a date
 * or a period, written as the language writes it; the API's English text where it cannot be. */
function writeTyped(typed: { type?: unknown; value?: unknown; text?: unknown }): string {
	const { type, value } = typed;
	if (type === 'number' && Number.isFinite(Number(value))) return formatDecimal(String(value));
	if (type === 'amount' && isMoney(value)) return formatMoney(value.amount, value.currency);
	if (type === 'date' && isIsoDay(String(value))) return formatDate(String(value));
	if (type === 'period' && isPeriod(value) && writePeriod(value.start, value.end))
		return writePeriod(value.start, value.end);
	return String(typed.text ?? '');
}

/** A field's value as a reason shows it: yes or no, not set, a name or text quoted as the
 * language quotes, a number, an amount, a date and a period in the formats of the UI. */
function writeValue(value: unknown): string {
	if (value === null || value === undefined) return m.value_unset();
	if (typeof value === 'boolean') return value ? m.value_yes() : m.value_no();
	if (typeof value === 'object') return writeTyped(value);
	const text = String(value);
	const inner = /^'(.*)'$/s.exec(text);
	return inner ? quoted(inner[1]) : text;
}

/** A period as a reason carries it, `2026-01-01/2026-03-31`, in the form of the UI (`2026-Q1`). */
function writeSpan(text: string): string {
	const [start, end = ''] = text.split('/');
	return writePeriod(start, end) || text;
}

function items(value: unknown): unknown[] {
	return Array.isArray(value) ? value : [value];
}

function write(value: unknown, kind: ReasonKind | undefined, options: ReasonOptions): string {
	switch (kind) {
		case 'number':
			return formatNumber(Number(value));
		case 'percent':
			return formatPercent(Number(value));
		case 'date':
			return formatDate(String(value));
		case 'value':
			return writeValue(value);
		case 'names':
			return formatList(
				items(value).map((name) => quoted(String(name))),
				'disjunction'
			);
		case 'fields':
			return formatList(items(value).map((name) => options.field?.(String(name)) ?? String(name)));
		case 'rule_values':
			return items(value)
				.map((item) => {
					const { rule, value: set } = (item ?? {}) as { rule?: unknown; value?: unknown };
					return `${quoted(String(rule))}: ${writeValue(set)}`;
				})
				.join(', ');
		case 'path':
			return items(value).map(String).join(' → ');
		case 'list':
			return formatList(items(value).map((name) => quoted(String(name))));
		case 'thing':
			return own(THINGS, String(value))?.() ?? String(value);
		case 'action':
			return own(ACTIONS, String(value))?.() ?? String(value);
		case 'field_type':
			return isFieldType(value) ? fieldTypeLabel(value) : String(value);
		case 'identifier_kind':
			return kindLabel(String(value));
		case 'period':
			return writeSpan(String(value));
		case 'right':
			return rightLabel(String(value));
		case 'model_call':
			return modelCallLabel(String(value));
		case 'bytes':
			return fileSize(Number(value));
		case 'media_types':
			return formatList(items(value).map((type) => fileTypeLabel(String(type))));
		case 'nodes':
			return formatList(
				items(value).map((node) => {
					const label = own<() => string>(NODE_LABELS, String(node));
					return label ? label() : String(node);
				})
			);
		case 'reason':
			return isReason(value) ? reasonText(value, options) : String(value ?? '');
		default:
			return String(value ?? '');
	}
}

const isReason = (value: unknown): value is Reason =>
	typeof value === 'object' && value !== null && 'code' in value;

/** Whether this UI has the words for the reason, and for those within it. */
function known(reason: Reason): boolean {
	const ours = ['text', 'error'].includes(reason.code) || Object.hasOwn(REASONS, reason.code);
	return ours && Object.values(reason.params).every((value) => !isReason(value) || known(value));
}

/** One reason in the user's language; its code where this UI does not know it. */
export function reasonText(reason: Reason, options: ReasonOptions = {}): string {
	const params = reason.params;
	let text: string;
	if (reason.code === 'text') text = String(params.text ?? '');
	else if (reason.code === 'error') text = String(params.detail ?? '');
	else {
		const entry = own<ReasonEntry>(REASONS, reason.code);
		const inputs = Object.fromEntries(
			Object.entries(params).map(([name, value]) => [
				name,
				write(value, entry?.kinds[name], options)
			])
		);
		text = entry?.message(inputs) ?? m.reason_not_known({ code: reason.code });
	}
	if (reason.subject) text = m.reason_about({ subject: reason.subject, text });
	if (reason.rule) text = m.reason_by_rule({ rule: reason.rule, text });
	if (reason.field) {
		text = m.reason_field({ field: options.field?.(reason.field) ?? reason.field, text });
	}
	return text;
}

/**
 * The reasons in the user's language, joined as the API joins them; `fallback` (the API's
 * English text) without reasons or where this UI does not know one of them.
 */
export function reasonsText(
	reasons: readonly Reason[] | null | undefined,
	fallback: string | null | undefined,
	options: ReasonOptions = {}
): string | null {
	if (!reasons?.length || (fallback && !reasons.every(known))) return fallback ?? null;
	return reasons.map((reason) => reasonText(reason, options)).join('; ');
}

/** Options that name check fields as the UI does (`field:<id>` by the field's name). */
export function labelled(lookup: Lookup | null): ReasonOptions {
	return { field: (name) => fieldLabel(name, lookup) };
}

/**
 * A reason a log entry's output holds beside its English text (`abstained_reason` beside
 * `abstained`, `problem_reason` beside `problem`), in the user's language; the text without it.
 */
export function outputReasonText(
	reason: unknown,
	fallback: unknown,
	options: ReasonOptions = {}
): string | null {
	const text = typeof fallback === 'string' && fallback ? fallback : null;
	if (!reason || typeof reason !== 'object' || !('code' in reason)) return text;
	return reasonsText([reason as Reason], text, options);
}
