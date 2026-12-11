/**
 * The conditions of the filters (`Filters.conditions`) behind their reference: an address names
 * them only by it (web/DESIGN.md, "No plain data in addresses"). The API seals conditions into a
 * reference (`POST /documents/conditions`) and opens one again (`GET …/{ref}`), for its user
 * only; the same conditions give the same reference. What the page learns along the way (a
 * lens, conditions just sealed) it keeps; a reference it has not met (after F5, a remembered
 * filter) it asks the API about, once.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { SvelteMap } from 'svelte/reactivity';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { isNetworkError } from '#lib/errors.ts';

type Schemas = components['schemas'];
/** Conditions as the API answers with them, a tree of groups (`{"all": [...], "not": true}`). */
export type FilterConditions =
	| Schemas['AllGroup_FilterConditionSchema_-Output']
	| Schemas['AnyGroup_FilterConditionSchema_-Output'];
/** One condition of them. */
export type FilterCondition = Schemas['FilterConditionSchema'];

// What each reference names; null where the API refused to open it (another user's, damaged).
const known = new SvelteMap<string, FilterConditions | null>();
// Asked once per page, answered or refused (asked again only where no answer came); not
// reactive.
// eslint-disable-next-line svelte/prefer-svelte-reactivity
const asked = new Set<string>();
// Counts the times the page forgot all of it: an answer that comes after one is dropped.
let epoch = 0;

/** Forget what every reference names, and what was asked: on signing out, the conditions of one
 * person (their senders, subjects, field texts) are not shown to the next. */
export function forgetConditions(): void {
	epoch += 1;
	known.clear();
	asked.clear();
}

/** What `ref` names, learned from an answer that carries both. */
export function rememberConditions(ref: string, conditions: FilterConditions): void {
	known.set(ref, conditions);
}

/** The conditions of `ref`: undefined while the API has not told them (then it asks), null
 * where it refused. */
export function conditionsOfRef(ref: string): FilterConditions | null | undefined {
	const found = known.get(ref);
	if (found === undefined && !asked.has(ref)) {
		asked.add(ref);
		void ask(ref);
	}
	return found;
}

async function ask(ref: string): Promise<void> {
	const forgotten = epoch;
	try {
		const opened = await unwrap(
			api.GET('/api/v1/documents/conditions/{ref}', { params: { path: { ref } } })
		);
		if (forgotten === epoch) known.set(ref, opened.conditions);
	} catch (error) {
		if (forgotten !== epoch) return;
		// No answer at all (offline): the next look asks again. A refusal stays: the chips say
		// the conditions are unknown.
		if (isNetworkError(error)) asked.delete(ref);
		else known.set(ref, null);
	}
}

/** The reference to `conditions` (none: null); throws where the API refuses them. */
export async function sealConditions(conditions: FilterConditions | null): Promise<string | null> {
	if (conditions === null) return null;
	const forgotten = epoch;
	const made = await unwrap(api.POST('/api/v1/documents/conditions', { body: { conditions } }));
	if (forgotten === epoch) known.set(made.ref, made.conditions);
	return made.ref;
}
