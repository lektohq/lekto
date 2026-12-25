/**
 * A list as it stands once the API has confirmed a change of one of its entries, before the
 * list itself is loaded again; and a set two people change at once.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */

/** `list` with `changed` in the place of the entry of its id. */
export function withChanged<T extends { id: string }>(list: readonly T[], changed: T): T[] {
	return list.map((entry) => (entry.id === changed.id ? changed : entry));
}

/** `list` without the entry `id`, which is gone. */
export function without<T extends { id: string }>(list: readonly T[], id: string): T[] {
	return list.filter((entry) => entry.id !== id);
}

/** What a person made of the set `before`, carried over to what it is `now`: what they put in is
 * in, what they took out is out, and the rest is as others left it meanwhile. */
export function carried<T>(before: readonly T[], after: readonly T[], now: readonly T[]): T[] {
	const kept = now.filter((item) => after.includes(item) || !before.includes(item));
	return [...kept, ...after.filter((item) => !before.includes(item) && !now.includes(item))];
}
