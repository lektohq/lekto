/**
 * A list read whole whose entries are switched on and off in their rows (rules, webhooks, intake
 * channels): the list as read, its problem, and the entries being switched meanwhile.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
 */
import { SvelteSet } from 'svelte/reactivity';
import { withChanged, without } from '#lib/entries.ts';
import { describeError } from '#lib/errors.ts';
import { latest } from '#lib/latest.ts';

export class SwitchList<T extends { id: string }> {
	/** Null until it is read. */
	items = $state<T[] | null>(null);
	/** Why reading it failed, until it succeeds. */
	problem = $state<string | null>(null);
	/** The entries being switched. */
	readonly busy = new SvelteSet<string>();
	readonly #read: (current: () => boolean) => Promise<T[]>;
	readonly #begin = latest();
	/** Whether the newest list asked for is on its way. */
	#loading = false;

	/** `read` gives the list; what it reads beside it, it keeps only while `current()`. */
	constructor(read: (current: () => boolean) => Promise<T[]>) {
		this.#read = read;
	}

	load = async (): Promise<void> => {
		const current = this.#begin();
		this.#loading = true;
		try {
			const found = await this.#read(current);
			if (current()) [this.items, this.problem] = [found, null];
		} catch (error) {
			if (current()) this.problem = describeError(error);
		}
		if (current()) this.#loading = false;
	};

	/** An entry saved, a new one (null) or `changed`: its row at once, while the list loads again;
	 * one asked for before is dropped. */
	saved = (changed: T | null): void => {
		if (changed) this.#take(changed);
		void this.load();
	};

	/** The entry `id` deleted: gone at once, while the list loads again. */
	deleted = (id: string): void => {
		if (this.items) this.items = without(this.items, id);
		void this.load();
	};

	/** An entry switched by `change`, kept as it comes back (null: it failed and was reported).
	 * A list on its way was asked for before: it is dropped, and asked for once more. */
	switch = async (id: string, change: () => Promise<T | null>): Promise<void> => {
		this.busy.add(id);
		const changed = await change();
		if (changed) {
			this.#take(changed);
			if (this.#loading) void this.load();
		}
		this.busy.delete(id);
	};

	#take(changed: T): void {
		if (this.items) this.items = withChanged(this.items, changed);
	}
}
