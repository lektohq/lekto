/** What references name, known to the page as if an answer of the API had told it. */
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
