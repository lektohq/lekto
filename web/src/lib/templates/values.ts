import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { byLabel, kindLabel, numberKinds, identifierKinds } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';

/** The values a template sees, as the server names them (`field.<key>` aside). */
export const TEMPLATE_NAMES = [
	'title',
	'contact',
	'document_type',
	'topic',
	'document_date',
	'added',
	'tags',
	'contact_groups',
	'document_type_groups',
	'space',
	'uploaded_by',
	'filename',
	'original_filename',
	'channel',
	'pages',
	'resubmission',
	'resubmission_note',
	'retain_until',
	'hidden'
] as const;
export type TemplateName = (typeof TEMPLATE_NAMES)[number];

/** The values only a document's editors see: a template field, whose value every reader reads,
 * never sees them (`templates.EDITORS_ONLY`). */
export const EDITORS_ONLY_NAMES: readonly TemplateName[] = ['resubmission', 'resubmission_note'];

export const TEMPLATE_NAME_LABELS: Record<TemplateName, () => string> = {
	title: m.field_title,
	contact: m.field_contact,
	document_type: m.field_document_type,
	topic: m.field_topic,
	document_date: m.field_date,
	added: m.template_value_added,
	tags: m.field_tags,
	contact_groups: m.template_value_contact_groups,
	document_type_groups: m.template_value_document_type_groups,
	space: m.field_space,
	uploaded_by: m.template_value_uploaded_by,
	filename: m.template_value_filename,
	original_filename: m.template_value_original_filename,
	channel: m.template_value_channel,
	pages: m.template_value_pages,
	resubmission: m.rule_field_resubmission,
	resubmission_note: m.template_value_resubmission_note,
	retain_until: m.rule_field_retention,
	hidden: m.rule_field_hidden
};

/** Who a template is for: a rule or title pattern, a webhook's body (JSON, more values), or a
 * template field (what it sees of other documents too, no steps). */
export type TemplatePurpose = 'rule' | 'webhook' | 'field';

/** The values of the document itself a template of `purpose` sees: a template field's not those
 * only editors see. */
export function ownNames(purpose: TemplatePurpose): readonly TemplateName[] {
	return purpose === 'field'
		? TEMPLATE_NAMES.filter((name) => !EDITORS_ONLY_NAMES.includes(name))
		: TEMPLATE_NAMES;
}

/** A document type as a template field's template names it (`related.<key>`). */
export interface TypeKey {
	id: string;
	key: string;
	name: string;
	/** Whether documents refer to those of the type (a contract). */
	relation_target?: boolean;
}

/** The values of another document a template field's template writes, by their names: the
 * main ones and its fields. */
const OTHER_NAMES = ['title', 'contact', 'document_type', 'document_date', 'tags'] as const;

/** What a template field's template sees of other documents: the one before in the series
 * (`series.previous.…`), with `own`, the fields of the field's types (all `fields` without
 * them); of each of `types` the newest related document (`related.<key>.…`, with the fields of
 * its type among `fields`) and all of them (`related_list.<key>`, a list). */
export function otherNames(
	types: readonly TypeKey[],
	fields: readonly FieldDefinition[],
	own: readonly FieldDefinition[] = fields
): { name: string; label: string }[] {
	const of = (
		prefix: string,
		fields: readonly FieldDefinition[],
		name: (value: string) => string
	) => [
		...OTHER_NAMES.map((value) => ({
			name: `${prefix}.${value}`,
			label: name(TEMPLATE_NAME_LABELS[value]())
		})),
		...fields.map((field) => ({ name: `${prefix}.field.${field.key}`, label: name(field.name) }))
	];
	return [
		...of('series.previous', own, (value) => m.template_value_previous({ value })),
		...types.flatMap((type) => [
			...of(`related.${type.key}`, usableFields(fields, type.id), (value) =>
				m.template_value_related({ type: type.name, value })
			),
			{
				name: `related_list.${type.key}`,
				label: m.template_value_related_list({ type: type.name })
			}
		])
	];
}

/** What a webhook's template sees besides a rule's values, as the server names them. */
export const WEBHOOK_TEMPLATE_NAMES = [
	'event.type',
	'event.id',
	'event.occurred_at',
	'document_id',
	'lane',
	'link',
	'rule.name',
	'rule.id',
	'task.id',
	'task.callback',
	'task.token',
	'task.deadline'
] as const;
export type WebhookTemplateName = (typeof WEBHOOK_TEMPLATE_NAMES)[number];

export const WEBHOOK_TEMPLATE_NAME_LABELS: Record<WebhookTemplateName, () => string> = {
	'event.type': m.template_value_event_type,
	'event.id': m.template_value_event_id,
	'event.occurred_at': m.template_value_event_occurred_at,
	document_id: m.template_value_document_id,
	lane: m.template_value_lane,
	link: m.template_value_link,
	'rule.name': m.template_value_rule_name,
	'rule.id': m.template_value_rule_id,
	'task.id': m.template_value_task_id,
	'task.callback': m.template_value_task_callback,
	'task.token': m.template_value_task_token,
	'task.deadline': m.template_value_task_deadline
};

/** What a rule's template sees in a rule with the trigger `date`, as the server names it: the
 * date it counts from by name, that date, and the day reached. */
export const TRIGGER_TEMPLATE_NAMES = ['trigger.date', 'trigger.day', 'trigger.reached'] as const;
export type TriggerTemplateName = (typeof TRIGGER_TEMPLATE_NAMES)[number];

export const TRIGGER_TEMPLATE_NAME_LABELS: Record<TriggerTemplateName, () => string> = {
	'trigger.date': m.template_value_trigger_date,
	'trigger.day': m.template_value_trigger_day,
	'trigger.reached': m.template_value_trigger_reached
};

/** What a rule's template sees of the steps before it that ask: `steps.<name>`, the answer. */
export function stepNames(steps: readonly string[]): { name: string; label: string }[] {
	return steps.map((step) => ({
		name: `steps.${step}`,
		label: m.template_value_step({ name: step })
	}));
}

/** The parts of a GiroCode a template sees (`facts.girocode.<part>`). */
const GIROCODE_PARTS = ['amount', 'iban', 'name', 'purpose', 'bic'] as const;

/** What a template sees of the document's facts: the first value of each kind
 * (`facts.<kind>`), the GiroCode on its pages, and all facts (`fact_list`). A person's kinds
 * alone are not among them. */
export function factNames(): { name: string; label: string }[] {
	const kinds = byLabel([...numberKinds(), ...identifierKinds()]);
	return [
		...kinds.map((kind) => ({
			name: `facts.${kind}`,
			label: m.template_value_fact({ kind: kindLabel(kind) })
		})),
		...GIROCODE_PARTS.map((part) => ({
			name: `facts.girocode.${part}`,
			label: m.template_value_girocode({ part: GIROCODE_LABELS[part]() })
		})),
		{ name: 'fact_list', label: m.template_value_fact_list() }
	];
}

const GIROCODE_LABELS: Record<(typeof GIROCODE_PARTS)[number], () => string> = {
	amount: m.code_giro_amount,
	iban: m.identifier_kind_iban,
	name: m.code_giro_name,
	purpose: m.code_giro_purpose,
	bic: m.code_giro_bic
};

/** The values a template of `purpose` sees, with their names, for completion and lists; in a
 * rule's step also what the steps before it that ask brought (`steps`), in a rule with the
 * trigger `date` (`dated`) the day it reached, in a template field's what it sees of other
 * documents (`others`, `otherNames`). */
export function templateNames(
	purpose: TemplatePurpose,
	steps: readonly string[] = [],
	others: readonly { name: string; label: string }[] = [],
	dated = false
): { name: string; label: string }[] {
	const own = [
		...ownNames(purpose).map((name) => ({ name, label: TEMPLATE_NAME_LABELS[name]() })),
		...(dated && purpose === 'rule'
			? TRIGGER_TEMPLATE_NAMES.map((name) => ({
					name,
					label: TRIGGER_TEMPLATE_NAME_LABELS[name]()
				}))
			: []),
		...factNames()
	];
	// A template field's template knows no steps; it sees other documents (`otherNames`).
	if (purpose === 'field') return [...own, ...others];
	const names = [...own, ...stepNames(steps)];
	if (purpose === 'rule') return names;
	return [
		...names,
		...WEBHOOK_TEMPLATE_NAMES.map((name) => ({
			name,
			label: WEBHOOK_TEMPLATE_NAME_LABELS[name]()
		}))
	];
}

/** The lists among a document's values: a template joins them (`{{ tags | join: ', ' }}`);
 * another document's tags as well (`isList`). */
export const LIST_NAMES: ReadonlySet<string> = new Set([
	'tags',
	'contact_groups',
	'document_type_groups',
	'fact_list'
]);

/** The fields a template may use: those of `documentType` (undefined: every field, as in a
 * rule; null: a type not saved yet, so the fields for every type). */
export function usableFields(
	fields: readonly FieldDefinition[],
	documentType: string | null | undefined
): FieldDefinition[] {
	return fields.filter(
		(field) =>
			documentType === undefined ||
			field.document_type_ids === null ||
			(documentType !== null && field.document_type_ids.includes(documentType))
	);
}

/** Whether the value at `path` is a list of words a template joins: a document's tags, those
 * of another document (`series.previous.tags`, `related.<type>.tags`). Not a field named so
 * (`….field.tags`), nor `related_list`: a list of documents. */
export function isList(path: string): boolean {
	return LIST_NAMES.has(path) || /^(series\.previous|related\.[^.]+)\.tags$/.test(path);
}
