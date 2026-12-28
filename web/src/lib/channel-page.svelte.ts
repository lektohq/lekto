/**
 * What the pages of a channel with a log share, those of a mailbox, an intake folder and a
 * webhook: the channel loaded by its address (a late answer for another one is dropped), its log
 * with the summary that comes with it, narrowed by a view (the outcomes) and by one rule or
 * event, both read anew after a break of the event stream, and the way out after deleting it.
 * What only an intake channel does stands under `runs`: a run on demand, and its end shown at
 * once. Create it while the page is set up, like `$effect`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
 */
import { untrack } from 'svelte';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import type { Segment } from '#lib/components/Segmented.svelte';
import { reportError, describeLoad, type LoadFailure } from '#lib/errors.ts';
import { events, type AdminEvent, type SystemEventType } from '#lib/events.svelte.ts';
import { formatNumber } from '#lib/i18n.ts';
import { latest } from '#lib/latest.ts';
import { stillHere } from '#lib/still-here.ts';
import { SummaryPager } from '#lib/summary-pager.svelte.ts';
import { onChange } from '#lib/watch.svelte.ts';

export interface ChannelLoaderSettings<Channel> {
	/** The id of the channel the address names. */
	id: () => string;
	load: (id: string) => Promise<Channel>;
	notFound: () => string;
}

/** The channel a page's address names; alone for a page that shows no log (its editor). */
export class ChannelLoader<Channel> {
	/** Null until it is there, and again once it is gone or out of reach. */
	channel = $state<Channel | null>(null);
	/** Why the last load failed; the channel read before stays. */
	failure = $state<LoadFailure | null>(null);
	readonly #settings: ChannelLoaderSettings<Channel>;
	readonly #begin = latest();

	constructor(settings: ChannelLoaderSettings<Channel>) {
		this.#settings = settings;
	}

	/** The address names another channel: nothing of the one before stays. */
	forget(): void {
		this.channel = null;
		this.failure = null;
	}

	/** The channel as a change of it came back; an answer asked for before is dropped. */
	take(changed: Channel): void {
		this.#begin();
		this.channel = changed;
	}

	/** Load the channel, if the address still names it, the newest answer counting; whether it
	 * is there. */
	async load(wanted: string): Promise<boolean> {
		const here = () => wanted === this.#settings.id();
		if (!here()) return false;
		const newest = this.#begin();
		try {
			const found = await this.#settings.load(wanted);
			if (here() && newest()) [this.channel, this.failure] = [found, null];
			return here() && this.channel !== null;
		} catch (error) {
			if (here() && newest()) {
				this.failure = describeLoad(error, this.#settings.notFound);
				if (this.failure.final) this.channel = null;
			}
			return false;
		}
	}
}

/** What differs between the pages: the calls, the views, the words. */
export interface ChannelPageSettings<
	Channel,
	Item,
	Summary,
	View extends string
> extends ChannelLoaderSettings<Channel> {
	/** The views of the log by outcome, in their order, with their names. */
	views: Record<View | 'all', () => string>;
	/** How many items of the summary a view shows. */
	count: (summary: Summary, view: View | 'all') => number;
	/** How many rows of its log a page shows at first. */
	pageSize: number;
	/** One page of its log, for a view and one rule or event (undefined for any). */
	loadItems: (
		id: string,
		choice: { view: View | 'all'; filter: string | undefined; offset: number; limit: number }
	) => Promise<{ items: Item[]; total: number }>;
	loadSummary: (id: string, filter: string | undefined) => Promise<Summary>;
	remove: (id: string) => Promise<unknown>;
	deleted: () => string;
	/** The page of channels, where a deleted one is left for. */
	back: string;
	/** The runs of an intake channel. */
	runs?: {
		/** A run on demand ("Jetzt einlesen", "Jetzt abrufen"). */
		start: (id: string) => Promise<unknown>;
		queued: () => string;
		/** The event that tells a run ended, and which channel it ran for. */
		ended: { type: SystemEventType; channel: (event: AdminEvent) => unknown };
	};
}

export class ChannelPage<
	Channel extends { id: string },
	Item,
	Summary,
	View extends string
> extends ChannelLoader<Channel> {
	editing = $state(false);
	removing = $state(false);
	running = $state(false);
	view = $state<View | 'all'>('all');
	/** The one rule or event the log is narrowed to; empty for any. */
	filter = $state('');
	readonly log: SummaryPager<Item, Summary>;
	/** The views of the log for its bar, counted once the summary is there. */
	readonly views: Segment[] = $derived.by(() => {
		const { views, count } = this.#settings;
		const summary = this.log.summary;
		return (Object.keys(views) as (View | 'all')[]).map((value) => ({
			value,
			label: views[value](),
			count: summary ? formatNumber(count(summary, value)) : undefined
		}));
	});
	readonly #settings: ChannelPageSettings<Channel, Item, Summary, View>;
	/** Whether the page has not been left. */
	readonly #stands = stillHere()();

	constructor(settings: ChannelPageSettings<Channel, Item, Summary, View>) {
		super(settings);
		this.#settings = settings;
		this.log = new SummaryPager<Item, Summary>(async (offset, limit) => {
			const id = settings.id();
			const filter = this.filter || undefined;
			const [found, summary] = await Promise.all([
				settings.loadItems(id, { view: this.view, filter, offset, limit }),
				settings.loadSummary(id, filter)
			]);
			return { items: found.items, total: found.total, summary };
		}, settings.pageSize);

		$effect(() => {
			const wanted = settings.id();
			this.forget();
			// Only the channel starts the page over, not the choice it reads while it loads. Its
			// log follows the channel: one that is not there has one problem on the page, not two.
			untrack(() => {
				this.view = 'all';
				this.filter = '';
				this.log.forget();
			});
			this.#open(wanted);
		});

		// Live: the end of a run of this channel shows what became of its items at once.
		const ended = settings.runs?.ended;
		if (ended) {
			$effect(() => {
				const wanted = settings.id();
				return events.on(ended.type, (event) => {
					if (ended.channel(event) === wanted) void this.#reload(wanted);
				});
			});
		}

		// Again after a break of the stream; not when the page opens, even if the stream broke
		// before.
		onChange(
			() => events.generation,
			() => void this.#reload(settings.id())
		);
	}

	/** The question about deleting the one before goes with it. */
	override forget(): void {
		super.forget();
		this.removing = false;
	}

	get summary(): Summary | null {
		return this.log.summary;
	}

	/** The view or the one rule or event narrows the log. */
	get filtered(): boolean {
		return this.view !== 'all' || this.filter !== '';
	}

	/** The channel, then its log. */
	#open(wanted: string): void {
		void this.load(wanted).then((found) => {
			if (found) untrack(() => void this.log.reset());
		});
	}

	/** Try again after a problem: what was read before is read anew in its place; a channel that
	 * never came, and its log with it, as when the page opens. */
	retry(): void {
		const wanted = this.#settings.id();
		if (this.channel) void this.#reload(wanted);
		else this.#open(wanted);
	}

	override async load(wanted: string): Promise<boolean> {
		const there = await super.load(wanted);
		if (this.failure?.final) this.log.forget();
		return there;
	}

	/** The channel again and, if it is there, the log as it stands. */
	async #reload(wanted: string): Promise<void> {
		if (await this.load(wanted)) await this.log.pager.refresh();
	}

	/** Show one of `views`. */
	show(next: string): void {
		this.view = next as View;
		void this.log.pager.go(1);
	}

	filterBy(next: string): void {
		this.filter = next;
		void this.log.pager.go(1);
	}

	async runNow(): Promise<void> {
		const { id, runs } = this.#settings;
		if (!runs) return;
		this.running = true;
		try {
			await runs.start(id());
			toast.success(runs.queued());
		} catch (error) {
			reportError(error);
		} finally {
			this.running = false;
		}
	}

	/** The dialog saved the channel as `changed`: its state and its log may have changed too. */
	async saved(changed: Channel | null): Promise<void> {
		if (changed?.id === this.#settings.id()) this.channel = changed;
		if (await this.load(this.#settings.id())) await this.log.pager.reload();
	}

	/** Delete the channel and leave its page. */
	async remove(): Promise<void> {
		const id = this.#settings.id();
		await this.#settings.remove(id);
		await this.deleted(id);
	}

	/** The channel `id` is gone (deleted here, or from its dialog): back to the page of channels,
	 * not to a page that cannot find it, but nobody who went on meanwhile. */
	async deleted(id: string): Promise<void> {
		toast.success(this.#settings.deleted());
		if (this.#stands() && id === this.#settings.id()) await goto(this.#settings.back);
	}
}
