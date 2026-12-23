/**
 * A list as it stands once the API has confirmed a change of one of its entries, before the
 * list itself is loaded again.
 */

/** `list` with `changed` in the place of the entry of its id. */
export function withChanged<T extends { id: string }>(list: readonly T[], changed: T): T[] {
	return list.map((entry) => (entry.id === changed.id ? changed : entry));
}

/** `list` without the entry `id`, which is gone. */
export function without<T extends { id: string }>(list: readonly T[], id: string): T[] {
	return list.filter((entry) => entry.id !== id);
}
