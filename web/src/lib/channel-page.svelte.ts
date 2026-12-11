/**
 * What the page of an intake folder and the page of a mailbox share: the channel loaded by its
 * address (a late answer for another one is dropped), its log with the summary that comes with
 * it, the choice of an outcome and of a rule, the end of a run shown at once
 * (`intake_folder.scanned`, `mailbox.fetched`), a run on demand, and the way out after deleting
 * it. Create it while the page is set up, like `$effect`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
 */
import { untrack } from 'svelte';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import { reportError, describeLoad, type LoadFailure } from '#lib/errors.ts';
import { events, type AdminEvent, type SystemEventType } from '#lib/events.svelte.ts';
import { SummaryPager, type SummaryPage } from '#lib/summary-pager.svelte.ts';
import { onChange } from '#lib/watch.svelte.ts';

/** What differs between the two pages: the calls, the event, the words. */
export interface ChannelPageSettings<Channel, Item, Summary, View extends string> {
	/** The id of the channel the address names. */
	id: () => string;
	/** The view that shows every outcome, where the page starts. */
	allView: View;
	/** How many rows of its log a page shows at first. */
	pageSize: number;
	load: (id: string) => Promise<Channel>;
	/** One page of its log with the summary, for an outcome (`view`) and a rule ('' for any). */
	loadLog: (
		id: string,
		choice: { view: View; rule: string; offset: number; limit: number }
	) => Promise<SummaryPage<Item, Summary>>;
	/** A run on demand ("Jetzt einlesen", "Jetzt abrufen"). */
	run: (id: string) => Promise<unknown>;
	remove: (id: string) => Promise<unknown>;
	/** The event that tells a run ended, and which channel it ran for. */
	ended: { type: SystemEventType; channel: (event: AdminEvent) => unknown };
	/** The page of channels, where a deleted one is left for. */
	back: string;
	notFound: () => string;
	queued: () => string;
	deleted: () => string;
}

export class ChannelPage<Channel, Item, Summary, View extends string> {
	channel = $state<Channel | null>(null);
	failure = $state<LoadFailure | null>(null);
	editing = $state(false);
	removing = $state(false);
	running = $state(false);
	view: View;
	rule = $state('');
	readonly log: SummaryPager<Item, Summary>;
	readonly #settings: ChannelPageSettings<Channel, Item, Summary, View>;

	constructor(settings: ChannelPageSettings<Channel, Item, Summary, View>) {
		this.#settings = settings;
		this.view = $state(settings.allView);
		this.log = new SummaryPager<Item, Summary>(
			(offset, limit) =>
				settings.loadLog(settings.id(), { view: this.view, rule: this.rule, offset, limit }),
			settings.pageSize
		);

		$effect(() => {
			const wanted = settings.id();
			this.channel = null;
			// Only the channel starts the page over, not the choice it reads while it loads. Its
			// log follows the channel: one that is not there has one problem on the page, not two.
			untrack(() => {
				this.view = settings.allView;
				this.rule = '';
				this.log.summary = null;
			});
			this.open(wanted);
		});

		// Live: the end of a run of this channel shows what became of its items at once.
		$effect(() => {
			const wanted = settings.id();
			return events.on(settings.ended.type, (event) => {
				if (settings.ended.channel(event) !== wanted) return;
				void this.#reload(wanted);
			});
		});

		// Again after a break of the stream; not when the page opens, even if the stream broke
		// before.
		onChange(
			() => events.generation,
			() => void this.#reload(settings.id())
		);
	}

	get summary(): Summary | null {
		return this.log.summary;
	}

	/** The view or the rule narrows the log. */
	get filtered(): boolean {
		return this.view !== this.#settings.allView || this.rule !== '';
	}

	/** Load the channel; whether it is there. */
	async load(wanted: string): Promise<boolean> {
		this.failure = null;
		try {
			const found = await this.#settings.load(wanted);
			const current = wanted === this.#settings.id();
			if (current) this.channel = found;
			return current;
		} catch (error) {
			if (wanted === this.#settings.id())
				this.failure = describeLoad(error, this.#settings.notFound);
			return false;
		}
	}

	/** The channel, then its log: when the page opens and when one tries again after a problem
	 * (the log was never asked for then). */
	open(wanted: string): void {
		void this.load(wanted).then((found) => {
			if (found) untrack(() => void this.log.reset());
		});
	}

	/** The channel again and, if it is there, the log as it stands. */
	async #reload(wanted: string): Promise<void> {
		if (await this.load(wanted)) await this.log.pager.refresh();
	}

	show(next: View): void {
		this.view = next;
		void this.log.pager.go(1);
	}

	chooseRule(next: string): void {
		this.rule = next;
		void this.log.pager.go(1);
	}

	async runNow(): Promise<void> {
		this.running = true;
		try {
			await this.#settings.run(this.#settings.id());
			toast.success(this.#settings.queued());
		} catch (error) {
			reportError(error);
		} finally {
			this.running = false;
		}
	}

	/** The dialog saved the channel: its state and its log may have changed. */
	async saved(): Promise<void> {
		if (await this.load(this.#settings.id())) await this.log.pager.reload();
	}

	/** Delete the channel and leave its page. */
	async remove(): Promise<void> {
		await this.#settings.remove(this.#settings.id());
		await this.deleted();
	}

	/** The channel is gone (deleted here, or from its dialog): back to the page of channels, not
	 * to a page that cannot find it. */
	async deleted(): Promise<void> {
		toast.success(this.#settings.deleted());
		await goto(this.#settings.back);
	}
}
