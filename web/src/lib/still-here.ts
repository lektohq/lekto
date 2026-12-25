// Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.

import { onDestroy } from 'svelte';

/**
 * Whether the person is still at what they asked for: an answer that arrives after they went on
 * takes nobody back. `shown` is what the view shows (the id of a document); call it while a
 * component is set up.
 *
 *     const here = stillHere(() => document.id);
 *     async function remove() {
 *         const still = here();
 *         await trashDocument(document);
 *         if (still()) await leave();
 *     }
 */
export function stillHere(shown: () => unknown = () => null): () => () => boolean {
	let gone = false;
	onDestroy(() => (gone = true));
	return () => {
		const asked = shown();
		return () => !gone && shown() === asked;
	};
}
