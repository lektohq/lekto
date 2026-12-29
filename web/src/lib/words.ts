/**
 * The words of the documents' search live in the history entry (`words`, `entry-state.ts`), never
 * in the address (web/DESIGN.md, "No plain data in addresses"): not in the browser history's
 * addresses, a bookmark or a `Referer`. `persistState` brings them back after a reload. Every
 * navigation of the documents list carries them on; a plain link (none in its state) opens the
 * list without words, or with those of the lens it names.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { entryState } from '#lib/entry-state.ts';
import { gotoWithState } from '#lib/held-state.ts';

/** The words the history entry shown holds: a string (empty: none) if a navigation set them,
 * else undefined. */
export function entryWords(): string | undefined {
	return entryState().words?.trim();
}

/** Open `url` searching for `words` (empty: none; undefined: those of the lens it names); `sort`:
 * the one the list stands in, where `url` names none (`sortOf`). */
export function gotoSearching(
	url: string,
	words: string | undefined,
	{ sort, ...options }: { sort?: string; replace?: boolean; reset?: boolean } = {}
): Promise<void> {
	const state = { ...(words !== undefined && { words }), ...(sort && { sort }) };
	return gotoWithState(url, state, options);
}
