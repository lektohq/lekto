/**
 * The conditions of the filters (`Filters.conditions`) behind their reference: an address names
 * them only by it (web/DESIGN.md, "No plain data in addresses"). The API seals conditions into a
 * reference (`POST /documents/conditions`) and opens one again (`GET …/{ref}`), for its user
 * only; the same conditions give the same reference. What the page learns along the way (a
 * lens, conditions just sealed) it keeps; a reference it has not met (after F5, a remembered
 * filter) it asks the API about, once (again after a failure that passes: `ref-cache`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { refCache } from '#lib/ref-cache.svelte.ts';

type Schemas = components['schemas'];
/** Conditions as the API answers with them, a tree of groups (`{"all": [...], "not": true}`). */
export type FilterConditions =
	| Schemas['AllGroup_FilterConditionSchema_-Output']
	| Schemas['AnyGroup_FilterConditionSchema_-Output'];
/** One condition of them. */
export type FilterCondition = Schemas['FilterConditionSchema'];

const known = refCache<FilterConditions>(async (ref) => {
	const opened = await unwrap(
		api.GET('/api/v1/documents/conditions/{ref}', { params: { path: { ref } } })
	);
	return opened.conditions;
});

/** Forget what every reference names, and what was asked: on signing out, the conditions of one
 * person (their senders, subjects, field texts) are not shown to the next. */
export function forgetConditions(): void {
	known.forget();
}

/** Learn from an answer on its way what the references in it name (`ref-cache`, `learn`). */
export function learnConditions<T>(
	answer: Promise<T>,
	named: (found: T) => [string, FilterConditions][]
): Promise<T> {
	return known.learn(answer, named);
}

/** The conditions of `ref`: undefined while the API has not told them (then it asks), null
 * where it refused. */
export function conditionsOfRef(ref: string): FilterConditions | null | undefined {
	return known.of(ref);
}

/** The reference to `conditions` (none: null); throws where the API refuses them. */
export async function sealConditions(conditions: FilterConditions | null): Promise<string | null> {
	if (conditions === null) return null;
	const made = await learnConditions(
		unwrap(api.POST('/api/v1/documents/conditions', { body: { conditions } })),
		(found) => [[found.ref, found.conditions]]
	);
	return made.ref;
}
