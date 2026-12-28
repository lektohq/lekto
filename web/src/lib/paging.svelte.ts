// Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
import { pageCount } from '#lib/pagination.ts';

/** A list that loads page by page ("load more"), with loading, empty and error states. */
export interface Page<T> {
	items: T[];
	/** The token for the next page; null on the last one. */
	next: string | number | null;
	/** How many items there are in all, if the API says (an estimate for a search). */
	total?: number | null;
}

export class PagedList<T> {
	items = $state<T[]>([]);
	loading = $state(false);
	error = $state<unknown>(null);
	next = $state<string | number | null>(null);
	loaded = $state(false);
	/** `Page.total` of the last page that counted; null while unknown. */
	total = $state<number | null>(null);
	#load: (after: string | number | null) => Promise<Page<T>>;
	// A reload while a page is in flight makes the older answer obsolete.
	#generation = 0;
	// The next page was asked for and is not there yet: on its way, or it failed.
	#growing = false;
	// The pages shown are being read again (`refresh`), or could not be.
	#refreshing = false;
	#onrefresh: (reading: Promise<boolean>) => void;

	/** `onrefresh` hears of each `refresh` as it begins, whoever asked for it. */
	constructor(
		load: (after: string | number | null) => Promise<Page<T>>,
		onrefresh: (reading: Promise<boolean>) => void = () => {}
	) {
		this.#load = load;
		this.#onrefresh = onrefresh;
	}

	get hasMore(): boolean {
		return this.next !== null;
	}

	get empty(): boolean {
		return this.loaded && !this.loading && this.error === null && this.items.length === 0;
	}

	/** Start over from the first page. */
	async reload(): Promise<void> {
		this.items = [];
		this.next = null;
		this.loaded = false;
		this.total = null;
		await this.#fetch(null, true);
	}

	/** Load the next page, or once more the one that failed. While the pages shown are read
	 * again, or where they could not be, with them: alone it would leave them as they were. */
	async more(): Promise<void> {
		if (this.next === null || this.loading) return;
		this.#growing = true;
		this.error = null;
		if (this.#refreshing) await this.refresh();
		else await this.#fetch(this.next, false);
	}

	/** Reload the pages shown so far without emptying the list (after an event), and with them
	 * the page asked for that is not there yet: an answer on its way to it is obsolete now.
	 * Whether the list is what the API said now (not where it failed, or something else loaded
	 * meanwhile). */
	refresh(): Promise<boolean> {
		const reading = this.#read();
		this.#onrefresh(reading);
		return reading;
	}

	async #read(): Promise<boolean> {
		const count = this.items.length + (this.#growing ? 1 : 0);
		const generation = ++this.#generation;
		this.#refreshing = true;
		this.loading = !this.loaded || this.#growing;
		let items: T[] = [];
		let next: string | number | null = null;
		let total: number | null | undefined;
		try {
			do {
				const page = await this.#load(next);
				if (generation !== this.#generation) return false;
				items = items.concat(page.items);
				next = page.next;
				total = page.total ?? total;
			} while (next !== null && items.length < count);
			this.items = items;
			this.next = next;
			if (total !== undefined) this.total = total;
			this.error = null;
			this.loaded = true;
			this.#growing = this.#refreshing = false;
			return true;
		} catch (error) {
			// A list already on screen stays; the next event or reload tries again.
			if (generation === this.#generation && this.loading) this.error = error;
			return false;
		} finally {
			if (generation === this.#generation) this.loading = false;
		}
	}

	async #fetch(after: string | number | null, replace: boolean): Promise<void> {
		const generation = ++this.#generation;
		this.#refreshing = false;
		this.loading = true;
		this.error = null;
		try {
			const page = await this.#load(after);
			if (generation !== this.#generation) return;
			this.items = replace ? page.items : this.items.concat(page.items);
			this.next = page.next;
			this.#growing = false;
			if (page.total !== undefined) this.total = page.total;
			this.loaded = true;
		} catch (error) {
			if (generation === this.#generation) this.error = error;
		} finally {
			if (generation === this.#generation) this.loading = false;
		}
	}
}

/** One page of a table at a time (`Pagination`), by offset and limit, with how many there are. */
export class Pager<T> {
	items = $state<T[]>([]);
	total = $state(0);
	/** The current page, from 1. */
	page = $state(1);
	loading = $state(false);
	error = $state<unknown>(null);
	loaded = $state(false);
	/** Items per page. */
	size = $state(0);
	#load: (offset: number, limit: number) => Promise<{ items: T[]; total: number }>;
	#generation = 0;
	// The items are not those of `page` and `size`: these are on their way, or they failed.
	#behind = true;

	constructor(
		load: (offset: number, limit: number) => Promise<{ items: T[]; total: number }>,
		size: number
	) {
		this.#load = load;
		this.size = size;
	}

	get pages(): number {
		return pageCount(this.total, this.size);
	}

	get empty(): boolean {
		return this.loaded && !this.loading && this.error === null && this.items.length === 0;
	}

	/** Show `page` (kept within the pages there are, a whole one). */
	async go(page: number): Promise<void> {
		this.page = Math.max(1, Math.floor(page));
		this.error = null;
		this.#behind = true;
		await this.#fetch();
	}

	/** Ask again for the page that failed. */
	async retry(): Promise<void> {
		await this.go(this.page);
	}

	/** Show `size` items per page, on the page that holds the first item shown so far. */
	async resize(size: number): Promise<void> {
		if (size === this.size) return;
		const first = (this.page - 1) * this.size;
		this.size = size;
		await this.go(Math.floor(first / size) + 1);
	}

	/** Start over from the first page. */
	async reload(): Promise<void> {
		this.items = [];
		this.total = 0;
		this.loaded = false;
		await this.go(1);
	}

	/** Load the current page again without emptying it (after an event or a poll); a page
	 * beyond the last one, now that there are fewer, becomes the last. */
	async refresh(): Promise<void> {
		await this.#fetch();
	}

	async #fetch(): Promise<void> {
		const generation = ++this.#generation;
		this.loading = this.#behind;
		try {
			let found = await this.#load((this.page - 1) * this.size, this.size);
			if (generation !== this.#generation) return;
			const last = Math.max(1, Math.ceil(found.total / this.size));
			if (this.page > last) {
				this.page = last;
				this.#behind = true;
				found = await this.#load((last - 1) * this.size, this.size);
				if (generation !== this.#generation) return;
			}
			this.items = found.items;
			this.total = found.total;
			this.error = null;
			this.loaded = true;
			this.#behind = false;
		} catch (error) {
			// A page already on screen stays; the next poll or reload tries again.
			if (generation === this.#generation && this.#behind) this.error = error;
		} finally {
			if (generation === this.#generation) this.loading = false;
		}
	}
}
