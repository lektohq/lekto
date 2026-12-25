/**
 * What is chosen for an action on many (web/DESIGN.md, "Choosing many"): ids, in the order they
 * were chosen.
 */
import { SvelteSet } from 'svelte/reactivity';

export class Chosen extends SvelteSet<string> {
	/** Choose `id`, or let go of it. */
	turn(id: string, on: boolean): void {
		if (on) this.add(id);
		else this.delete(id);
	}

	/** Choose these too (a page). */
	addAll(ids: Iterable<string>): void {
		for (const id of ids) this.add(id);
	}

	/** Let go of these (an action took them). */
	drop(ids: Iterable<string>): void {
		for (const id of ids) this.delete(id);
	}

	/** Let go of what left a list that loads page by page, which showed `before` and shows `now`.
	 * While there is `more` to load, one that stood behind the last shown now may only have moved
	 * down to a page not loaded: it stays chosen. */
	follow(before: readonly string[], now: readonly string[], more: boolean): void {
		if (!more) return this.keep(now);
		const last = before.indexOf(now.at(-1) ?? '');
		const reached = last < 0 ? before : before.slice(0, last);
		this.drop(reached.filter((id) => !now.includes(id)));
	}

	/** Let go of what is not among `ids`: it is not shown any more. */
	keep(ids: readonly string[]): void {
		for (const id of [...this]) if (!ids.includes(id)) this.delete(id);
	}
}
