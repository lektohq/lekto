/** Builders for tests of the document rules: ids, fields and what the API answers of a rule. */
import type { ApiCondition, ApiDefinition, ApiGroup, FieldInfo } from '#lib/rules/model.ts';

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
): ApiCondition {
	return { field, op, value, field_id: null, case_sensitive: false, ...extra };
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
