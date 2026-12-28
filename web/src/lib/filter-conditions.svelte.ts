/**
 * The conditions of the filters (`Filters.conditions`) behind their reference: an address names
 * them only by it (web/DESIGN.md, "No plain data in addresses"). The API seals conditions into a
 * reference (`POST /documents/conditions`) and opens one again (`GET …/{ref}`), for its user
 * only; the same conditions give the same reference. What the page learns along the way (a
 * lens, conditions just sealed) it keeps; a reference it has not met (after F5, a remembered
 * filter) it asks the API about, once (again after a failure that passes: `ref-cache`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import type { Filters } from '#lib/filters.ts';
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

// The changes of the conditions one after the other: through once the filters hold the last.
let turn: Promise<unknown> = Promise.resolve();
// Counts the pages left: a change asked on one of them is for filters that are no more.
let left = 0;

/** Forget what every reference names, and what was asked: on signing out, the conditions of one
 * person (their senders, subjects, field texts) are not shown to the next. */
export function forgetConditions(): void {
	known.forget();
	turn = Promise.resolve();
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

/**
 * Changes the conditions of `filters`, one change at a time: one made while another is being
 * sealed waits, and `change` gets what that one leaves. `take` brings the filters to the page,
 * done once they hold them; on the filters as they stand then, and not where something else set
 * their conditions meanwhile (a reset, a lens) or their page is left (`dropChanges`); what asked
 * for it may close before (the bar in its sheet). Throws where the API refuses the conditions.
 */
export function changeConditions(
	filters: () => Filters,
	change: (conditions: FilterConditions | null) => FilterConditions | null,
	take: (filters: Filters) => unknown
): Promise<void> {
	const page = left;
	const mine = turn.then(async () => {
		if (page !== left) return;
		const from = filters().conditions;
		const before = from === null ? null : conditionsOfRef(from);
		if (before === undefined) return; // not told yet: nothing replaces what is not known
		const after = change(before);
		if (after === before) return;
		const ref = await sealConditions(after);
		if (page === left && filters().conditions === from)
			await take({ ...filters(), conditions: ref });
	});
	turn = mine.catch(() => {});
	return mine;
}

/** The changes still under way are taken no more: for the page of the filters, as it is left. */
export function dropChanges(): void {
	left += 1;
}

/** Lets the changes made from now on wait for `change` too, which gives the filters their
 * conditions itself: the dialog, whose tree holds all of them. */
export function holdChanges(change: Promise<void>): void {
	turn = Promise.allSettled([turn, change]);
}

/** Once no change of the conditions is under way. */
export async function changesThrough(): Promise<void> {
	let waited: Promise<unknown>;
	do {
		waited = turn;
		await waited;
	} while (waited !== turn);
}
