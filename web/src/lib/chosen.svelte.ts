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

	/** Let go of what is not among `ids`: it is not shown any more. */
	keep(ids: readonly string[]): void {
		for (const id of [...this]) if (!ids.includes(id)) this.delete(id);
	}
}
