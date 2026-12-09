/**
 * The intake channels of one kind in the tab "Eingangskanäle" (mailboxes, folders): the list
 * as loaded, its problem, and the one being switched on or off meanwhile.
 */
import { describeError } from '#lib/errors.ts';

export class ChannelList<T extends { id: string }> {
	/** Null while they load. */
	channels = $state<T[] | null>(null);
	problem = $state<string | null>(null);
	/** The channel being switched. */
	busy = $state<string | null>(null);
	readonly #read: () => Promise<T[]>;

	constructor(read: () => Promise<T[]>) {
		this.#read = read;
	}

	load = async (): Promise<void> => {
		this.problem = null;
		try {
			this.channels = await this.#read();
		} catch (error) {
			this.problem = describeError(error);
		}
	};

	/** A channel switched by `change`, kept as it comes back (null: it failed and was reported). */
	switch = async (id: string, change: () => Promise<T | null>): Promise<void> => {
		this.busy = id;
		const changed = await change();
		if (changed) {
			this.channels = (this.channels ?? []).map((item) =>
				item.id === changed.id ? changed : item
			);
		}
		this.busy = null;
	};
}
