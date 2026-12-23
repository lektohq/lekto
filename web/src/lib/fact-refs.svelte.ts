/**
 * The values behind the references of the `fact` filter (`/identifiers/refs`): an address names
 * a fact's value only by its reference (web/DESIGN.md, "No plain data in addresses"). What the
 * page learns along the way (a lens, an open identifier, a value typed into the filter) it keeps
 * for the labels; a reference it has not met (after F5, a remembered filter) it asks the API
 * about, once (again after a failure that passes: `ref-cache`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { IdentifierKind } from '#lib/identifiers.ts';
import { refCache } from '#lib/ref-cache.svelte.ts';

const key = (kind: IdentifierKind, ref: string) => `${kind}:${ref}`;

// Keyed by kind and reference.
const values = refCache<string>(async (entry) => {
	const at = entry.indexOf(':');
	const kind = entry.slice(0, at) as IdentifierKind;
	const ref = entry.slice(at + 1);
	const found = await unwrap(
		api.GET('/api/v1/identifiers/refs/{kind}/{ref}', { params: { path: { kind, ref } } })
	);
	return found.value;
});

/** Forget every value and what was asked: on signing out, the values of one person are not
 * shown to the next. */
export function forgetRefs(): void {
	values.forget();
}

/** What a reference names, as an answer that carries both tells it. */
export interface NamedRef {
	kind: IdentifierKind;
	ref: string;
	value: string;
}

/** Learn from an answer on its way what the references in it name (`ref-cache`, `learn`). */
export function learnRefs<T>(answer: Promise<T>, named: (found: T) => NamedRef[]): Promise<T> {
	return values.learn(answer, (found) =>
		named(found).map(({ kind, ref, value }) => [key(kind, ref), value])
	);
}

/** The value of `ref`: undefined while the API has not told it (then it asks), null where it
 * refused. */
export function refValue(kind: IdentifierKind, ref: string): string | null | undefined {
	return values.of(key(kind, ref));
}

/** The reference to `value` as written (normalised by the API); throws for a value that is
 * none of its kind. */
export async function refOf(kind: IdentifierKind, value: string): Promise<string> {
	const made = await learnRefs(
		unwrap(api.POST('/api/v1/identifiers/refs', { body: { kind, value } })),
		(found) => [found]
	);
	return made.ref;
}
