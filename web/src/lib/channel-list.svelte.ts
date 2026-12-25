/**
 * The intake channels of one kind in the tab "Eingangskanäle" (mailboxes, folders): the list
 * as loaded, its problem, and those being switched on or off meanwhile.
 */
import { SvelteSet } from 'svelte/reactivity';
import { withChanged, without } from '#lib/entries.ts';
import { describeError } from '#lib/errors.ts';
import { latest } from '#lib/latest.ts';

export class ChannelList<T extends { id: string }> {
	/** Null while they load. */
	channels = $state<T[] | null>(null);
	problem = $state<string | null>(null);
	/** The channels being switched. */
	readonly busy = new SvelteSet<string>();
	readonly #read: () => Promise<T[]>;
	readonly #begin = latest();

	constructor(read: () => Promise<T[]>) {
		this.#read = read;
	}

	load = async (): Promise<void> => {
		const current = this.#begin();
		this.problem = null;
		try {
			const found = await this.#read();
			if (current()) this.channels = found;
		} catch (error) {
			if (current()) this.problem = describeError(error);
		}
	};

	/** A channel saved, a new one (null) or `changed`: its row at once, while the list loads
	 * again; one asked for before is dropped. */
	saved = (changed: T | null): void => {
		if (changed && this.channels) this.channels = withChanged(this.channels, changed);
		void this.load();
	};

	/** The channel `id` deleted in its dialog: gone at once, while the list loads again. */
	deleted = (id: string): void => {
		if (this.channels) this.channels = without(this.channels, id);
		void this.load();
	};

	/** A channel switched by `change`, kept as it comes back (null: it failed and was reported). */
	switch = async (id: string, change: () => Promise<T | null>): Promise<void> => {
		this.busy.add(id);
		const changed = await change();
		if (changed) this.saved(changed);
		this.busy.delete(id);
	};
}
