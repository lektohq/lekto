/**
 * The documents one steps through from an open one, previous and next: those that stand open in
 * the inbox, or those of the document list, in the order of the place it was opened from
 * (web/DESIGN.md, "Navigation between list and detail").
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { SvelteSet } from 'svelte/reactivity';
import type { components } from '#lib/api/schema.ts';
import { latest } from '#lib/latest.ts';

/** A document of the inbox, with the tab it stands under. */
export type InboxPlace = components['schemas']['InboxPlaceOut'];

/** The order of the inbox or of a list: its first documents, and how many it has. */
export interface Order<Place> {
	places: readonly Place[];
	total: number;
}

export interface Neighbours {
	/** From 1; null if the document is not (or no longer) among them. */
	position: number | null;
	total: number;
	previous: string | null;
	next: string | null;
}

/**
 * The documents before and after `id` among `ids`; none for a document that is not among them
 * (it left the inbox, or the list is another one). `beyond`: how many follow that `ids` does
 * not name.
 */
export function neighbours(ids: readonly string[], id: string, beyond = 0): Neighbours {
	const total = ids.length + beyond;
	const index = ids.indexOf(id);
	if (index < 0) return { position: null, total, previous: null, next: null };
	return {
		position: index + 1,
		total,
		previous: ids[index - 1] ?? null,
		next: ids[index + 1] ?? null
	};
}

/**
 * The places read anew: `now` in its order, with each place of `before` that `keeps` and that
 * `now` lacks put back after the nearest place before it that is still there (first if none is).
 */
export function keepPlaces<Place extends { id: string }>(
	before: readonly Place[],
	now: readonly Place[],
	keeps: (place: Place) => boolean
): Place[] {
	const places = [...now];
	// Built and read at once, nothing reacts to it.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const ids = new Set(places.map((place) => place.id));
	for (const [index, place] of before.entries()) {
		if (ids.has(place.id) || !keeps(place)) continue;
		let at = 0;
		for (let back = index - 1; back >= 0 && at === 0; back--) {
			at = places.findIndex((item) => item.id === before[back].id) + 1;
		}
		places.splice(at, 0, place);
		ids.add(place.id);
	}
	return places;
}

/**
 * The places of one inbox or list, for the document that is open. They are read once and stay
 * while one steps on; what may have changed them reads them anew (`read`). The open document
 * keeps its place whatever the answer says (it may leave while shown: seen, confirmed); with
 * `keepsEvery` (the list) each one does.
 */
export class StepPlaces<Place extends { id: string }> {
	#known = $state.raw<readonly Place[] | null>(null);
	#beyond = $state(0);
	// Those that left by what this tab did or heard, until an answer asked for since names them.
	#left = new SvelteSet<string>();
	#reach: boolean | null = null;
	#begin = latest();
	#open: () => string;
	#keepsEvery: boolean;

	/** In their order; null before they were read. */
	readonly all: readonly Place[] | null = $derived(
		this.#known?.filter((place) => place.id === this.#open() || !this.#left.has(place.id)) ?? null
	);
	/** Where the open document stands among them; null before they were read. */
	readonly around: Neighbours | null = $derived.by(() => {
		const ids = this.all?.map((place) => place.id);
		return ids ? neighbours(ids, this.#open(), this.#beyond) : null;
	});

	/** `open`: the id of the document that is open. */
	constructor(open: () => string, { keepsEvery = false }: { keepsEvery?: boolean } = {}) {
		this.#open = open;
		this.#keepsEvery = keepsEvery;
	}

	/** Read them anew in `reach` (whether of all users): another one keeps the open document
	 * alone. The newest answer counts; throws when it failed, unless a later one was asked for. */
	async read(reach: boolean, ask: () => Promise<Order<Place>>): Promise<void> {
		const current = this.#begin();
		// This answer knows of those that left before it was asked for.
		const left = [...this.#left];
		let now: Order<Place>;
		try {
			now = await ask();
		} catch (error) {
			if (current()) throw error;
			return;
		}
		if (!current()) return;
		const open = this.#open();
		const every = this.#keepsEvery && this.#reach === reach;
		this.#known = keepPlaces(this.#known ?? [], now.places, (place) => every || place.id === open);
		this.#beyond = now.total - now.places.length;
		this.#reach = reach;
		for (const id of left) if (now.places.some((place) => place.id === id)) this.#left.delete(id);
	}

	/** `id` leaves once one steps on from it: seen, or found gone. */
	leave(id: string): void {
		this.#left.add(id);
	}

	/** `id` leaves at once, the open one too: decided, or deleted. */
	drop(id: string): void {
		this.#left.add(id);
		this.#known = this.#known?.filter((place) => place.id !== id) ?? null;
	}
}

/**
 * The document to open after confirming `id`: the next one in the inbox that waits for a
 * decision (yellow or red), else the first such before it; never one in processing or a new
 * one. Null if none is left: back to the inbox.
 */
export function nextDecision(places: readonly InboxPlace[], id: string): string | null {
	const index = places.findIndex((place) => place.id === id);
	const order = index < 0 ? places : [...places.slice(index + 1), ...places.slice(0, index)];
	return (
		order.find((place) => place.id !== id && (place.tab === 'review' || place.tab === 'intervene'))
			?.id ?? null
	);
}
