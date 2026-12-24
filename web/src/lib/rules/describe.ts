/** Texts of the rule builder: fields, operators, actions, problems; a rule as sentences. */
import { formatList, formatNumber } from '#lib/i18n.ts';
import { fieldText } from '#lib/card-fields.ts';
import { describeValue } from '#lib/describe.ts';
import { FOLDER_FIELD_LABELS } from '#lib/folder-fields.ts';
import { kindLabel } from '#lib/identifiers.ts';
import {
	byId,
	spaceLabel,
	userLabel,
	userName,
	type FieldDefinition,
	type Lookup
} from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { receiverOf } from '#lib/space-suggestion.ts';
import type {
	ActionNode,
	ActionType,
	ApiAction,
	DateNode,
	End,
	FieldType,
	Channel,
	ConditionField,
	ConditionNode,
	Operator,
	Problem,
	Trigger,
	Unit
} from '#lib/rules/model.ts';
import {
	dateFromApi,
	comparedKind,
	mailPart,
	isTagField,
	isTemplated,
	LIMITS,
	type Source,
	isDateBase
} from '#lib/rules/model.ts';
import { session } from '#lib/session.svelte.ts';
import { pathLabel } from '#lib/tags.ts';
import {
	flagLabel,
	importanceLabel,
	MAIL_FIELD_LABELS,
	type MailField,
	type MailOperator
} from '#lib/mail-traits.ts';

const CONDITION_FIELDS: Record<Exclude<ConditionField, 'field'>, () => string> = {
	contact: m.field_contact,
	contact_group: m.rule_field_contact_group,
	document_type: m.field_document_type,
	document_type_group: m.rule_field_document_type_group,
	topic: m.field_topic,
	tags: m.field_tags,
	channel: m.rule_field_channel,
	text: m.rule_field_text,
	document_date: m.field_date,
	resubmission: m.rule_field_resubmission,
	retention: m.rule_field_retention,
	hidden: m.rule_field_hidden,
	step: m.rule_field_step,
	fact: m.rule_field_fact,
	relation: m.rule_field_relation,
	// The words of the mail rules' fields, as of the mail ("Mail: Absender").
	mail_mailbox: () => m.rule_field_of_mail({ field: m.mail_rule_mailbox() }),
	mail_sender: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.sender() }),
	mail_recipient: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.recipient() }),
	mail_to: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.to() }),
	mail_cc: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.cc() }),
	mail_subject: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.subject() }),
	mail_importance: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.importance() }),
	mail_keyword: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.keyword() }),
	mail_flag: () => m.rule_field_of_mail({ field: MAIL_FIELD_LABELS.flag() }),
	// The folder's parts in the words of the folder rules ("Ordner: Unterordner").
	folder: m.rule_field_folder,
	folder_subfolder: () => m.rule_field_of_folder({ field: FOLDER_FIELD_LABELS.subfolder() }),
	folder_filename: () => m.rule_field_of_folder({ field: FOLDER_FIELD_LABELS.filename() })
};

/** A source of conditions as the subject choice names it ("Mail", "Ordner"). */
export const SOURCE_LABELS: Record<Source, () => string> = {
	mail: m.rule_field_mail,
	folder: m.rule_field_folder
};

/** The second choice after a source, by the name of what it chooses ("Angabe der Mail"). */
export const SOURCE_PART_LABELS: Record<Source, () => string> = {
	mail: m.rule_condition_mail_part,
	folder: m.rule_condition_folder_part
};

/** A part of a source as the second choice after it names it ("Absender" after "Mail",
 * "Eingangsordner" after "Ordner"); a rule's text keeps "Mail: Absender" (`fieldLabel`). */
export function partLabel(field: ConditionField): string {
	const part = mailPart(field);
	if (part) return MAIL_FIELD_LABELS[part]();
	switch (field) {
		case 'mail_mailbox':
			return m.mail_rule_mailbox();
		case 'folder':
			return m.rule_folder_part_folder();
		case 'folder_subfolder':
			return FOLDER_FIELD_LABELS.subfolder();
		case 'folder_filename':
			return FOLDER_FIELD_LABELS.filename();
		default:
			return fieldLabel(field);
	}
}

export function fieldLabel(field: ConditionField): string {
	return field === 'field' ? m.rule_field_field() : CONDITION_FIELDS[field]();
}

export const TRIGGER_LABELS: Record<Trigger, () => string> = {
	ingest: m.rule_trigger_ingest,
	change: m.rule_trigger_change,
	date: m.rule_trigger_date
};

/** A shift's size in words: "14 days", "1 month". */
export const SHIFTS: Record<Unit, (count: number) => string> = {
	days: (count) =>
		count === 1
			? m.rule_date_days_one({ count: formatNumber(count) })
			: m.rule_date_days({ count: formatNumber(count) }),
	weeks: (count) =>
		count === 1
			? m.rule_date_weeks_one({ count: formatNumber(count) })
			: m.rule_date_weeks({ count: formatNumber(count) }),
	months: (count) =>
		count === 1
			? m.rule_date_months_one({ count: formatNumber(count) })
			: m.rule_date_months({ count: formatNumber(count) }),
	years: (count) =>
		count === 1
			? m.rule_date_years_one({ count: formatNumber(count) })
			: m.rule_date_years({ count: formatNumber(count) })
};

export const UNIT_LABELS: Record<Unit, () => string> = {
	days: m.rule_date_unit_days,
	weeks: m.rule_date_unit_weeks,
	months: m.rule_date_unit_months,
	years: m.rule_date_unit_years
};

export const END_LABELS: Record<End, () => string> = {
	month: m.rule_date_end_month,
	quarter: m.rule_date_end_quarter,
	year: m.rule_date_end_year
};

const ENDS_OF: Record<End, (when: string) => string> = {
	month: (when) => m.rule_date_at_end_month({ when }),
	quarter: (when) => m.rule_date_at_end_quarter({ when }),
	year: (when) => m.rule_date_at_end_year({ when })
};

/** What a date is counted for: the trigger of a rule, a retention period, or the day of a step
 * that sets the resubmission. */
export type DatePurpose = 'rule' | 'retention' | 'resubmission';

type FixedBase = Exclude<DateNode['base'], 'field'>;

/** The bases besides the date fields: their names, and what may count from each. A period counts
 * from no date a person or a period sets, and the day a rule runs is known to its steps alone. */
const DATE_BASES: Record<FixedBase, { label: () => string; purposes: readonly DatePurpose[] }> = {
	document_date: {
		label: m.rule_date_base_document_date,
		purposes: ['rule', 'retention', 'resubmission']
	},
	added: { label: m.rule_date_base_added, purposes: ['rule', 'retention', 'resubmission'] },
	resubmission: { label: m.rule_date_base_resubmission, purposes: ['rule', 'resubmission'] },
	retention: { label: m.rule_date_base_retention, purposes: ['rule', 'resubmission'] },
	run_day: { label: m.rule_date_base_run_day, purposes: ['resubmission'] }
};

type ChosenBase = Pick<DateNode, 'base' | 'fieldId' | 'bound'>;

/** A base as the value of an option: its name, a date field's `field:<id>`, a period's
 * `field:<id>:start` or `:end`. */
export function baseOption({ base, fieldId, bound }: ChosenBase): string {
	if (base !== 'field') return base;
	return `field:${fieldId ?? ''}${bound ? `:${bound}` : ''}`;
}

/** The base an option stands for (`baseOption`). */
export function readBaseOption(value: string): ChosenBase {
	if (value in DATE_BASES) return { base: value as FixedBase, fieldId: null, bound: null };
	const [, fieldId, bound] = value.split(':');
	return { base: 'field', fieldId, bound: bound === 'start' || bound === 'end' ? bound : null };
}

/** The bases to choose from for `purpose`: the fixed ones, each date field, each period's start
 * and end. */
export function baseOptions(
	purpose: DatePurpose,
	lookup: { fields: readonly FieldDefinition[] }
): { value: string; label: string }[] {
	const fixed = (Object.keys(DATE_BASES) as FixedBase[])
		.filter((base) => DATE_BASES[base].purposes.includes(purpose))
		.map((base): ChosenBase => ({ base, fieldId: null, bound: null }));
	const ofFields = lookup.fields
		.filter(isDateBase)
		.flatMap((field) =>
			(field.data_type === 'period' ? (['start', 'end'] as const) : [null]).map(
				(bound): ChosenBase => ({ base: 'field', fieldId: field.id, bound })
			)
		);
	return [...fixed, ...ofFields].map((base) => ({
		value: baseOption(base),
		label: dateBaseLabel(base, lookup)
	}));
}

/** The base of the trigger `date` by name: "Document date", a field's name, of a period
 * "Term · end". */
export function dateBaseLabel(
	date: Pick<DateNode, 'base' | 'fieldId' | 'bound'>,
	lookup: { fields: readonly FieldDefinition[] } | null
): string {
	if (date.base !== 'field') return DATE_BASES[date.base].label();
	const field = fieldOf(date.fieldId, lookup)?.name ?? m.rule_unknown();
	if (date.bound === 'start') return m.rule_date_base_start({ field });
	if (date.bound === 'end') return m.rule_date_base_end({ field });
	return field;
}

/** The trigger `date` in words: "14 days before “Cancellable by”, at the end of the month". */
export function describeDate(
	date: DateNode,
	lookup: { fields: readonly FieldDefinition[] } | null
): string {
	const base = dateBaseLabel(date, lookup);
	const when =
		date.direction === 'on'
			? m.rule_date_on({ base })
			: date.direction === 'before'
				? m.rule_date_before({ shift: SHIFTS[date.unit](date.count), base })
				: m.rule_date_after({ shift: SHIFTS[date.unit](date.count), base });
	return date.endOf === null ? when : ENDS_OF[date.endOf](when);
}

/** When a rule runs, in words: its triggers, the trigger `date` as its date
 * ("When a document arrives · 14 days before “Cancellable by”"). */
export function describeTriggers(
	triggers: readonly Trigger[],
	date: DateNode | null,
	lookup: Lookup | null
): string {
	return triggers
		.map((trigger) =>
			trigger === 'date' && date ? describeDate(date, lookup) : TRIGGER_LABELS[trigger]()
		)
		.join(' · ');
}

export const CHANNEL_LABELS: Record<Channel, () => string> = {
	web: m.rule_channel_web,
	api: m.rule_channel_api,
	migration: m.rule_channel_migration,
	mail: m.rule_channel_mail,
	folder: m.rule_channel_folder
};

export const ACTION_LABELS: Record<ActionType, () => string> = {
	set_space: m.rule_action_set_space,
	set_contact: m.rule_action_set_contact,
	set_document_type: m.rule_action_set_document_type,
	set_topic: m.rule_action_set_topic,
	set_title: m.rule_action_set_title,
	add_tags: m.rule_action_add_tags,
	remove_tags: m.rule_action_remove_tags,
	set_field: m.rule_action_set_field,
	force_review: m.rule_action_force_review,
	send_webhook: m.rule_action_send_webhook,
	ask_webhook: m.rule_action_ask_webhook,
	notify: m.rule_action_notify,
	set_resubmission: m.rule_action_set_resubmission,
	hide: m.rule_action_hide,
	trash: m.rule_action_trash,
	condition: m.rule_action_condition
};

const OPERATORS: Record<Operator, () => string> = {
	is: m.rule_op_is,
	in: m.rule_op_in,
	contains: m.rule_op_contains,
	matches: m.rule_op_matches,
	gt: m.rule_op_number_gt,
	lt: m.rule_op_number_lt,
	present: m.rule_op_present,
	missing: m.rule_op_missing,
	overlaps: m.rule_op_overlaps,
	starts_with: m.rule_op_starts_with,
	ends_with: m.rule_op_ends_with
};
const TAG_OPERATORS: Partial<Record<Operator, () => string>> = {
	contains: m.rule_op_tags_contains,
	in: m.rule_op_tags_in,
	present: m.rule_op_tags_present,
	missing: m.rule_op_tags_missing
};
// "Bezug | auf ein Dokument vom Typ | Rechnung": the documents it refers to.
const RELATION_OPERATORS: Partial<Record<Operator, () => string>> = {
	is: m.rule_op_relation_is,
	in: m.rule_op_relation_in,
	present: m.rule_op_relation_present,
	missing: m.rule_op_relation_missing
};
const DATE_OPERATORS: Partial<Record<Operator, () => string>> = {
	is: m.rule_op_date_is,
	gt: m.rule_op_date_gt,
	lt: m.rule_op_date_lt
};
const NUMBER_OPERATORS: Partial<Record<Operator, () => string>> = {
	is: m.rule_op_number_is
};
const PERIOD_OPERATORS: Partial<Record<Operator, () => string>> = {
	gt: m.rule_op_period_gt,
	lt: m.rule_op_period_lt
};
// A path "passt auf Muster" (`*`, `**`), no regular expression.
const PATH_OPERATORS: Partial<Record<Operator, () => string>> = {
	matches: m.rule_op_path_matches
};

/** The operator in the words of the field: tags "has", dates "after", numbers "greater". */
export function operatorLabel(
	field: ConditionField,
	op: Operator,
	type: FieldType | null = null
): string {
	const part = mailPart(field);
	if (part) return mailOperatorLabel(part, op as MailOperator);
	const kind = comparedKind(field);
	let special: Partial<Record<Operator, () => string>> = {};
	if (isTagField(field)) special = TAG_OPERATORS;
	else if (field === 'relation') special = RELATION_OPERATORS;
	else if (kind === 'day' || type === 'date') special = DATE_OPERATORS;
	else if (type === 'number' || type === 'amount') special = NUMBER_OPERATORS;
	else if (type === 'period') special = PERIOD_OPERATORS;
	else if (kind === 'path') special = PATH_OPERATORS;
	return (special[op] ?? OPERATORS[op])();
}

/** A comparison of a path in its words, in a folder rule and in a document rule alike. */
export function pathOperatorLabel(op: Operator): string {
	return operatorLabel('folder_subfolder', op);
}

/** A comparison of a mail's field in its words, in a mail rule and in a document rule alike:
 * keywords are a mail's tags ("Schlagwörter enthalten Lekto"), attachments are there or not. */
export function mailOperatorLabel(field: MailField, op: MailOperator): string {
	if (field === 'attachments') {
		return op === 'present' ? m.mail_rule_attachments_present() : m.mail_rule_attachments_missing();
	}
	const special = field === 'keyword' ? TAG_OPERATORS[op] : undefined;
	return (special ?? OPERATORS[op])();
}

const PROBLEMS: Record<Problem['code'], (params: Record<string, string | number>) => string> = {
	name: () => m.rule_error_name(),
	name_long: (params) => m.rule_error_text_long({ max: formatNumber(Number(params.max)) }),
	priority: () => m.rule_error_priority(),
	triggers: () => m.rule_error_triggers(),
	value: () => m.rule_error_value(),
	choose: () => m.rule_error_choose(),
	list: () => m.rule_error_list(),
	list_long: (params) => m.rule_error_list_long({ max: formatNumber(Number(params.max)) }),
	text_long: (params) => m.rule_error_text_long({ max: formatNumber(Number(params.max)) }),
	date: () => m.rule_error_date(),
	number: () => m.rule_error_number(),
	amount: () => m.rule_error_amount(),
	period: () => m.rule_error_period(),
	field: () => m.rule_error_field(),
	operator: () => m.rule_error_operator(),
	group_empty: () => m.rule_error_group_empty(),
	conditions_many: (params) =>
		m.rule_error_conditions_many({ max: formatNumber(Number(params.max)) }),
	depth: (params) => m.rule_error_depth({ max: formatNumber(Number(params.max)) }),
	actions_none: () => m.rule_error_actions_none(),
	actions_many: (params) => m.rule_error_actions_many({ max: formatNumber(Number(params.max)) }),
	twice: () => m.rule_error_twice(),
	triggers_ask: () => m.rule_error_triggers_ask(),
	step_name: () => m.rule_error_step_name(),
	timeout: (params) => m.rule_error_timeout({ max: formatNumber(Number(params.max)) }),
	path: () => m.rule_error_path(),
	step_unknown: () => m.rule_error_step_unknown(),
	pattern: () => m.rule_error_pattern({ max: formatNumber(LIMITS.stars) }),
	shift: (params) => m.rule_error_shift({ max: formatNumber(Number(params.max)) }),
	after_trash: () => m.rule_error_after_trash()
};

export function problemText(problem: Problem): string {
	return PROBLEMS[problem.code](problem.params ?? {});
}

/** A name for an id, or "unknown" for something deleted or not visible. */
export function nameOf(id: string, list: readonly { id: string; name: string }[]): string {
	return list.find((entry) => entry.id === id)?.name ?? m.rule_unknown();
}

function fieldOf(id: string | null, lookup: { fields: readonly FieldDefinition[] } | null) {
	return lookup?.fields.find((field) => field.id === id) ?? null;
}

/** A condition as the user reads it: "Contact is Telekom". */
export function describeCondition(condition: ConditionNode, lookup: Lookup | null): string {
	const field = fieldOf(condition.fieldId, lookup);
	const subject =
		condition.field === 'field'
			? (field?.name ?? m.rule_unknown())
			: condition.field === 'step'
				? `steps.${condition.path ?? ''}`
				: condition.field === 'fact'
					? factSubject(condition)
					: fieldLabel(condition.field);
	const op = operatorLabel(condition.field, condition.op, field?.data_type ?? null);
	if (condition.value === null) return `${subject} ${op}`;
	const values = Array.isArray(condition.value) ? condition.value : [condition.value];
	const text = values.map((value) => describeConditionValue(condition, value, lookup)).join(', ');
	const quoted =
		condition.field === 'text' ||
		((condition.op === 'contains' || condition.op === 'matches') &&
			condition.field !== 'mail_keyword');
	const shown = quoted && !isTagField(condition.field) ? m.rule_quoted({ text }) : text;
	const caseNote = condition.caseSensitive ? ` (${m.rule_case_sensitive()})` : '';
	return `${subject} ${op} ${shown}${caseNote}`;
}

/** A number condition's subject: its kind ("Invoice number"), "Number" while it has none. */
function factSubject(condition: ConditionNode): string {
	return condition.factKind ? kindLabel(condition.factKind) : m.rule_field_fact();
}

function describeConditionValue(
	condition: ConditionNode,
	value: unknown,
	lookup: Lookup | null
): string {
	if (typeof value !== 'string') return describeValue(value, null);
	switch (comparedKind(condition.field)) {
		case 'contact':
			return nameOf(value, lookup?.contacts ?? []);
		case 'document_type':
			return nameOf(value, lookup?.documentTypes ?? []);
		case 'tag':
			return tagName(value, lookup);
		case 'mailbox':
			return nameOf(value, lookup?.mailboxes ?? []);
		case 'folder':
			return nameOf(value, lookup?.folders ?? []);
		case 'channel':
			return CHANNEL_LABELS[value as Channel]?.() ?? value;
		case 'importance':
			return importanceLabel(value);
		case 'flag':
			return flagLabel(value);
		case 'keyword':
		case 'text':
		case 'path':
			return value;
		default:
			if (condition.op === 'contains' || condition.op === 'matches') return value;
			return describeValue(value, null);
	}
}

/** The template of an action (a title, a field's value given as a template, a review's reason)
 * and what stands before it ("Set field: Note = "); null for an action without one. */
export function actionTemplate(
	action: ActionNode | ApiAction,
	lookup: Lookup | null
): { lead: string; template: string } | null {
	const label = ACTION_LABELS[action.type]();
	switch (action.type) {
		case 'set_title':
			return { lead: `${label}: `, template: action.template };
		case 'force_review':
			return { lead: `${label}: `, template: action.reason };
		case 'notify':
			return { lead: `${label} ${recipientsOf(action, lookup)}: `, template: action.title };
		case 'set_field': {
			const field = fieldOf(action.field_id, lookup);
			if (!field || typeof action.value !== 'string' || !isTemplated(field, action.value))
				return null;
			return { lead: `${label}: ${field.name} = `, template: action.value };
		}
	}
	return null;
}

/** Where a rule files, as its editor offers it (`spaceOptions`): another user's personal
 * space, member or not, as a hand-over ("Hand over to Erika"), any other space by its label. */
function targetName(id: string, lookup: Lookup | null): string {
	if (!lookup) return m.rule_unknown();
	const receiver = receiverOf(id, lookup, { id: session.user?.id });
	if (receiver) return m.move_hand_over({ name: userLabel(receiver) });
	const space = byId(lookup.spaces).get(id);
	return space ? spaceLabel(space, lookup.users, session.user?.id) : m.rule_unknown();
}

/** Whom a notification goes to: the editors of the space, or the persons by name. */
function recipientsOf(
	action: Extract<ApiAction, { type: 'notify' }>,
	lookup: Lookup | null
): string {
	if (action.recipients === 'editors') return m.rule_notify_editors();
	return formatList(action.user_ids.map((id) => userName(lookup?.users ?? [], id)));
}

/** A tag by its path ("Insurance › Health"); unknown ones as such. */
function tagName(id: string, lookup: Lookup | null): string {
	const tag = lookup?.tags.find((entry) => entry.id === id);
	return tag ? pathLabel(tag) : nameOf(id, []);
}

/** An action as the user reads it: "Add tags: Tax, Bills". */
export function describeAction(action: ActionNode | ApiAction, lookup: Lookup | null): string {
	const label = ACTION_LABELS[action.type]();
	switch (action.type) {
		case 'set_space':
			return `${label}: ${targetName(action.space_id, lookup)}`;
		case 'set_contact':
			return `${label}: ${nameOf(action.contact_id, lookup?.contacts ?? [])}`;
		case 'set_document_type':
			return `${label}: ${nameOf(action.document_type_id, lookup?.documentTypes ?? [])}`;
		case 'set_topic':
			return `${label}: ${tagName(action.topic_id, lookup)}`;
		case 'set_title':
			return `${label}: ${m.rule_quoted({ text: action.template })}`;
		case 'add_tags':
		case 'remove_tags':
			return `${label}: ${action.tag_ids.map((id) => tagName(id, lookup)).join(', ')}`;
		case 'set_field': {
			const field = fieldOf(action.field_id, lookup);
			const value = field ? fieldText(action.value, field) : describeValue(action.value, null);
			return `${label}: ${field?.name ?? m.rule_unknown()} = ${value}`;
		}
		case 'force_review':
			return `${label}: ${m.rule_quoted({ text: action.reason })}`;
		case 'send_webhook': {
			const webhook = lookup?.webhooks?.find((entry) => entry.id === action.webhook_id);
			return `${label}: ${webhook?.name ?? m.rule_webhook_unknown()}`;
		}
		case 'ask_webhook': {
			const webhook = lookup?.webhooks?.find((entry) => entry.id === action.webhook_id);
			const name = webhook?.name ?? m.rule_webhook_unknown();
			return `${label}: ${name} ${m.rule_ask_as({ name: action.name })}`;
		}
		case 'notify':
			return `${label} ${recipientsOf(action, lookup)}: ${m.rule_quoted({ text: action.title })}`;
		case 'set_resubmission': {
			const when = describeDate(dateFromApi(action.date), lookup);
			return action.note
				? `${label}: ${when}, ${m.rule_quoted({ text: action.note })}`
				: `${label}: ${when}`;
		}
		case 'hide':
		case 'trash':
		case 'condition':
			return label;
	}
}
