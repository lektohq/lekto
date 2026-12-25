/** Builders for tests of the rules: ids, fields and what the API answers of a document, mail or
 * folder rule. */
import type { components } from '#lib/api/schema.ts';
import type { ApiCondition, ApiDefinition, ApiGroup, FieldInfo } from '#lib/rules/model.ts';

type Schemas = components['schemas'];
type Rule = Schemas['RuleOut'];
type RuleVersion = Schemas['RuleVersionOut'];
type MailRule = Schemas['MailRuleOut'];
type FolderRule = Schemas['FolderRuleOut'];

const MADE = { created_at: '2026-10-08T10:00:00Z', updated_at: '2026-10-08T10:00:00Z' };

/** The rule `r1` of everyone's documents: on, for each document that comes in, without a
 * condition or an action. */
export function ruleOf(changes: Partial<Rule> = {}): Required<Rule> {
	return {
		id: 'r1',
		name: 'Strom',
		scope: 'global',
		space_id: null,
		priority: 100,
		triggers: ['ingest'],
		date: null,
		conditions: { all: [], not: false },
		actions: [],
		version: 1,
		enabled: true,
		disabled_reason: null,
		dates_since: null,
		managed_by_document_type_id: null,
		...MADE,
		...changes
	};
}

/** The first version of `ruleOf()`, saved by nobody any more. */
export function ruleVersionOf(changes: Partial<RuleVersion> = {}): Required<RuleVersion> {
	const { name, scope, space_id, priority, triggers, date, conditions, actions } = ruleOf();
	return {
		rule_id: 'r1',
		version: 1,
		name,
		scope,
		space_id,
		priority,
		triggers,
		date,
		conditions,
		actions,
		created_at: MADE.created_at,
		created_by: null,
		...changes
	};
}

/** The rule `r1` of the mailbox `m1`: on, takes the attachments of each mail for `user-1`, and
 * leaves the mail as it is. */
export function mailRuleOf(changes: Partial<MailRule> = {}): Required<MailRule> {
	return {
		id: 'r1',
		mailbox_id: 'm1',
		name: 'Rechnungen',
		priority: 100,
		conditions: null,
		parts: 'attachments',
		user_id: 'user-1',
		space_id: null,
		text_type_id: null,
		after: [],
		enabled: true,
		disabled_reason: null,
		...MADE,
		...changes
	};
}

/** The rule `r1` of the intake folder `f1`: on, takes each file for `user-1`. */
export function folderRuleOf(changes: Partial<FolderRule> = {}): Required<FolderRule> {
	return {
		id: 'r1',
		folder_id: 'f1',
		name: 'Scanner',
		priority: 100,
		conditions: null,
		user_id: 'user-1',
		space_id: null,
		enabled: true,
		disabled_reason: null,
		...MADE,
		...changes
	};
}

/** An id by its number: the same one for the same number. */
export const ID = (n: number) => `01999d5e-${String(n).padStart(4, '0')}-7c1e-b6a3-2f4d5e6f7a8b`;

/** A field of each data type, by the number of its id. */
export const FIELDS: FieldInfo[] = [
	{ id: ID(101), data_type: 'text', choices: [] },
	{ id: ID(102), data_type: 'link', choices: [] },
	{ id: ID(103), data_type: 'number', choices: [] },
	{ id: ID(104), data_type: 'amount', choices: [] },
	{ id: ID(105), data_type: 'date', choices: [] },
	{ id: ID(106), data_type: 'boolean', choices: [] },
	{ id: ID(107), data_type: 'choice', choices: ['monthly', 'yearly'] },
	{ id: ID(108), data_type: 'period', choices: [] }
];

/** A condition as the API answers with it. */
export function cond(
	field: ApiCondition['field'],
	op: ApiCondition['op'],
	value: ApiCondition['value'] = null,
	extra: Partial<ApiCondition> = {}
): Required<ApiCondition> {
	return {
		field,
		op,
		value,
		field_id: null,
		path: null,
		case_sensitive: false,
		fact_kind: null,
		...extra
	};
}

/** A condition on the field of `FIELDS` with the id of this number. */
export const fieldCondition = (
	n: number,
	op: ApiCondition['op'],
	value: ApiCondition['value'] = null
) => cond('field', op, value, { field_id: ID(n) });

/** A rule as the API answers with it. */
export function definition(
	conditions: ApiGroup,
	actions: ApiDefinition['actions'] = []
): ApiDefinition {
	return {
		name: 'Everything',
		priority: 250,
		triggers: ['change', 'ingest'],
		date: null,
		conditions,
		actions
	};
}
