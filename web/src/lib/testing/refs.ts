/** What references name, known to the page as if an answer of the API had told it, and the
 * conditions a reference stands for. */
import type { components } from '#lib/api/schema.ts';
import { learnRefs, type NamedRef } from '#lib/fact-refs.svelte.ts';
import { learnConditions, type FilterConditions } from '#lib/filter-conditions.svelte.ts';

/** The page knows the value of a fact's reference. */
export async function knowRef(...named: [NamedRef['kind'], string, string]): Promise<void> {
	const [kind, ref, value] = named;
	await learnRefs(Promise.resolve({ kind, ref, value }), (found) => [found]);
}

/** The page knows the conditions behind a reference. */
export async function knowConditions(ref: string, conditions: FilterConditions): Promise<void> {
	await learnConditions(Promise.resolve(conditions), (found) => [[ref, found]]);
}

type FilterCondition = components['schemas']['FilterConditionSchema'];

/** A condition of the filters as the API answers with it. */
export function filterConditionOf(
	field: FilterCondition['field'],
	op: FilterCondition['op'],
	value: FilterCondition['value'] = null,
	changes: Partial<FilterCondition> = {}
): Required<FilterCondition> {
	return { field, op, value, field_id: null, fact_kind: null, ...changes };
}

/** What the API answers with for a condition a page sends: what it leaves out as null. */
export function asTold(sent: FilterCondition): Required<FilterCondition> {
	return filterConditionOf(sent.field, sent.op, sent.value ?? null, sent);
}

/** What the API answers with for the conditions a page sends: each as `asTold`, each group with
 * its `not`. */
export function sealedAs(sent: ConditionsSent): FilterConditions {
	const items = (list: ConditionsSent['all']) =>
		list?.map((item) => ('field' in item ? asTold(item) : sealedAs(item)));
	const not = sent.not ?? false;
	return (
		sent.any ? { any: items(sent.any), not } : { all: items(sent.all) ?? [], not }
	) as FilterConditions;
}
type ConditionsSent = {
	all?: (FilterCondition | ConditionsSent)[];
	any?: (FilterCondition | ConditionsSent)[];
	not?: boolean;
};
