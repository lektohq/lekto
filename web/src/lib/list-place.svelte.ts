/**
 * The place in a list one comes back to (web/DESIGN.md, "Navigation between list and detail").
 * The page keeps its place itself, in its `snapshot` (the back button) and in the history entry
 * of the way back (`page.state.place`, the link "Dokumente" of a document), and goes there once
 * the list has loaded; the focus then stands on the document one comes back from
 * (`returnTo.takeDocument`), so that J goes on from it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { tick } from 'svelte';
import { focusLeft } from '#lib/list-keys.ts';
import type { LeftDocument } from '#lib/return-to.svelte.ts';

/** Where one stood in a list: how far down, and how many items a list that loads more showed. */
export interface Place {
	y: number;
	loaded?: number;
}

export class ListPlace {
	/** The place to come back to; null: none, or reached. */
	wanted = $state<Place | null>(null);
	/** The document one comes back from, as the list opened. */
	#left: LeftDocument | null = null;

	/** The list opened after the document `left` showed: once it comes back to its place, the
	 * focus stands on it (`focusLeft`). */
	cameFrom(left: LeftDocument | null): void {
		this.#left = left;
	}

	/** Come back to `place` once the list has loaded; anything else than a place is none. */
	want(place: unknown): void {
		if (typeof place !== 'object' || place === null) return;
		const { y, loaded } = place as { y?: unknown; loaded?: unknown };
		if (typeof y !== 'number' || !Number.isFinite(y)) return;
		this.wanted = { y, loaded: typeof loaded === 'number' ? loaded : undefined };
	}

	/** The list stands as it loaded: go to the place wanted, once, and put the focus on the
	 * document one comes back from in `list`. */
	async reach(list: () => HTMLElement | null = () => null): Promise<void> {
		const place = this.wanted;
		if (!place) return;
		this.wanted = null;
		await tick();
		window.scrollTo(0, place.y);
		const left = this.#left;
		this.#left = null;
		const element = list();
		if (left && element) focusLeft(element, left);
	}
}
