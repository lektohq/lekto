/**
 * The values behind the references of the `fact` filter (`/identifiers/refs`): an address names
 * a fact's value only by its reference (web/DESIGN.md, "No plain data in addresses"). What the
 * page learns along the way (a lens, an open identifier, a value typed into the filter) it keeps
 * for the labels; a reference it has not met (after F5, a remembered filter) it asks the API
 * about, once.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { SvelteMap } from 'svelte/reactivity';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import { isNetworkError } from '#lib/errors.ts';
import type { IdentifierKind } from '#lib/identifiers.ts';

const values = new SvelteMap<string, string>();
// Asked once per page, answered or refused (asked again only where no answer came); not
// reactive.
// eslint-disable-next-line svelte/prefer-svelte-reactivity
const asked = new Set<string>();
// Counts the times the page forgot all of it: an answer that comes after one is dropped.
let epoch = 0;

/** Forget every value and what was asked: on signing out, the values of one person are not
 * shown to the next. */
export function forgetRefs(): void {
	epoch += 1;
	values.clear();
	asked.clear();
}

const key = (kind: IdentifierKind, ref: string) => `${kind}:${ref}`;

/** What `ref` names, learned from an answer that carries both. */
export function rememberRef(kind: IdentifierKind, ref: string, value: string): void {
	values.set(key(kind, ref), value);
}

/** The value of `ref`, or null while the API has not told it (then it asks). */
export function refValue(kind: IdentifierKind, ref: string): string | null {
	const known = values.get(key(kind, ref));
	if (known === undefined && !asked.has(key(kind, ref))) {
		asked.add(key(kind, ref));
		void ask(kind, ref);
	}
	return known ?? null;
}

async function ask(kind: IdentifierKind, ref: string): Promise<void> {
	const forgotten = epoch;
	try {
		const found = await unwrap(
			api.GET('/api/v1/identifiers/refs/{kind}/{ref}', { params: { path: { kind, ref } } })
		);
		if (forgotten === epoch) values.set(key(kind, ref), found.value);
	} catch (error) {
		if (forgotten !== epoch) return;
		// No answer at all (offline): the next label asks again. A refusal (a reference of
		// another instance, a damaged one, a value only in documents out of the user's reach)
		// stays: the label names the kind only.
		if (isNetworkError(error)) asked.delete(key(kind, ref));
	}
}

/** The reference to `value` as written (normalised by the API); throws for a value that is
 * none of its kind. */
export async function refOf(kind: IdentifierKind, value: string): Promise<string> {
	const made = await unwrap(api.POST('/api/v1/identifiers/refs', { body: { kind, value } }));
	rememberRef(made.kind, made.ref, made.value);
	return made.ref;
}
