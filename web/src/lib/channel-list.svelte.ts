/**
 * The intake channels of one kind in the tab "Eingangskanäle" (mailboxes, folders): the list
 * as loaded, its problem, and the one being switched on or off meanwhile.
 */
import { withChanged, without } from '#lib/entries.ts';
import { describeError } from '#lib/errors.ts';
import { latest } from '#lib/latest.ts';

export class ChannelList<T extends { id: string }> {
	/** Null while they load. */
	channels = $state<T[] | null>(null);
	problem = $state<string | null>(null);
	/** The channel being switched. */
	busy = $state<string | null>(null);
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

	/** A channel saved in its dialog, a new one (null) or `changed`: the list loads again. */
	saved = (changed: T | null): void => {
		if (changed) this.#take(changed);
		void this.load();
	};

	/** The channel `id` deleted in its dialog: gone at once, while the list loads again. */
	deleted = (id: string): void => {
		if (this.channels) this.channels = without(this.channels, id);
		void this.load();
	};

	/** A channel switched by `change`, kept as it comes back (null: it failed and was reported). */
	switch = async (id: string, change: () => Promise<T | null>): Promise<void> => {
		this.busy = id;
		const changed = await change();
		if (changed) this.#take(changed);
		this.busy = null;
	};

	#take(changed: T): void {
		if (this.channels) this.channels = withChanged(this.channels, changed);
	}
}
