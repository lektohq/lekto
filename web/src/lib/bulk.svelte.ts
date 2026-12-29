/**
 * An action on many documents as the page follows it (`POST /documents/bulk`, then its state
 * every second until it is done or failed). The page owns the run, not the bar that shows it.
 * `stop()` ends the following; a poll in flight changes nothing after it. Taking deleted
 * documents back ("Rückgängig" of the toast) runs beside it, on its own: it goes on once the
 * page is left, and says how it ended.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
import { toast } from 'svelte-sonner';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import type { apiQuery } from '#lib/filters.ts';
import { bulkResult } from '#lib/bulk.ts';
import { LIST_PAUSE_MS } from '#lib/coalesce.ts';
import { isPassing, reportError } from '#lib/errors.ts';
import { formatNumber } from '#lib/i18n.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { skippedDialog, type Names } from '#lib/skipped-dialog.svelte.ts';
import { trashedToast } from '#lib/trash.ts';

export type BulkOperation = components['schemas']['BulkOperationOut'];
export type BulkAction = components['schemas']['BulkActionIn'];

/** The documents an action is for: `ids` one by one, else every hit of `query` (the filters, or
 * a tab of the inbox) and, with them, `words` (the search; they go in the body, never in an
 * address). */
export interface BulkSelection {
	ids: string[] | null;
	query: Partial<ReturnType<typeof apiQuery>> & {
		inbox_tab?: components['schemas']['OpenInboxTab'];
	};
	words?: string;
}

/** What a page does for the actions it runs. */
export interface BulkPage {
	/** Its action ended: what it took is let go of, `taken` by id, null: every hit of a filter.
	 * What was chosen meanwhile stays. */
	onended: (taken: readonly string[] | null) => void;
	/** Documents changed, by its action or by taking deleted ones back: the list loads again. */
	onchanged: () => void;
	/** What it names its documents by, asked for as an action starts: what the action skips may
	 * have left the list by then, or the person the page ("Details", `lib/skipped-dialog.svelte.ts`). */
	names: () => { documents: Iterable<{ id: string; title: string }>; lookup: Lookup | null };
}

/** How long between two polls of a running operation. */
export const POLL = 1000;

export class BulkRun {
	/** The operation while it runs; null between actions. */
	operation = $state<BulkOperation | null>(null);
	/** The last action that skipped documents, until the next one starts: the bar keeps its
	 * "Details" (`BulkHint`). */
	last = $state<BulkOperation | null>(null);
	/** An action is asked for, and not answered yet. */
	#starting = $state(false);
	#left = false;
	/** Of every document the page listed as an action began. */
	#names: Names = { titles: {}, lookup: null };
	#page: BulkPage;

	constructor(page: BulkPage) {
		this.#page = page;
	}

	/** An action runs, from the call of `start` until it ends: the bar holds its actions, and
	 * shows how far it has come. */
	get busy(): boolean {
		return this.#starting || this.operation !== null;
	}

	/** How long the events of a burst may pause before the page reads its list (`coalesced`): while
	 * an action runs, until the next poll has told whether it ended, so that its last events and
	 * its end read the list once. */
	get pause(): number {
		return this.busy ? POLL + LIST_PAUSE_MS : LIST_PAUSE_MS;
	}

	/** Start `action` on `selection` and follow it until it ends; nothing while another runs.
	 * Throws what the API refused. */
	async start(selection: BulkSelection, action: BulkAction): Promise<void> {
		if (this.busy) return;
		this.#starting = true;
		const { documents, lookup } = this.#page.names();
		const listed = Array.from(documents, ({ id, title }) => [id, title] as const);
		this.#names = { titles: { ...this.#names.titles, ...Object.fromEntries(listed) }, lookup };
		try {
			const operation = await begin(selection, action);
			if (this.#left) return;
			this.last = null;
			this.operation = operation;
			void this.#follow(operation.id, selection.ids);
		} finally {
			this.#starting = false;
		}
	}

	/** Show what the `last` action skipped. */
	details(): void {
		if (this.last) this.#show(this.last);
	}

	#show({ skipped }: BulkOperation): void {
		skippedDialog.show(skipped, this.#names);
	}

	/** Stop following: no poll changes the state after this (the page is left). */
	stop(): void {
		this.#left = true;
	}

	/** Follow the page's action on `ids` (null: on every hit) until it ends. */
	async #follow(id: string, ids: string[] | null): Promise<void> {
		const ended = await endOf(
			id,
			() => this.#left,
			(state) => (this.operation = state)
		);
		if (this.#left) return;
		this.operation = null;
		if (ended) this.#say(ended, ids);
		this.#page.onended(ids);
		this.#page.onchanged();
	}

	/** Take deleted documents back. Its user signing out ends it, not the page being left. */
	async #takeBack(ids: string[]): Promise<void> {
		const user = session.user?.id;
		const { id } = await begin({ ids, query: {} }, { kind: 'restore' });
		this.last = null;
		const ended = await endOf(id, () => session.user?.id !== user);
		if (ended) this.#say(ended, ids);
		if (!this.#left) this.#page.onchanged();
	}

	/** Say what an action on `ids` did; the bar keeps the "Details" of what it skipped. */
	#say(operation: BulkOperation, ids: string[] | null): void {
		const skipped = operation.skipped.length;
		const description = skipped > 0 ? m.bulk_skipped({ count: formatNumber(skipped) }) : undefined;
		if (skipped > 0) this.last = operation;
		if (operation.status === 'failed') {
			toast.error(m.bulk_failed(), { description: bulkResult(operation) });
		} else if (operation.kind === 'delete' && operation.changed > 0) {
			// Those that went to the trash have their way there and back, also where others did
			// not: the bar keeps the "Details" of the skipped (`last`).
			trashedToast({
				count: operation.changed,
				description,
				undo: this.#back(operation, ids)
			});
		} else if (skipped > 0) {
			toast.warning(bulkResult(operation), {
				description,
				action: { label: m.bulk_details(), onClick: () => this.#show(operation) }
			});
		} else {
			toast.success(allDone(operation) ?? bulkResult(operation));
		}
	}

	/** The way back of deleted documents chosen by id, without the skipped ones, which did not go
	 * to the trash. */
	#back({ skipped }: BulkOperation, ids: string[] | null): (() => Promise<void>) | null {
		const stayed = skipped.map((entry) => entry.document_id);
		const trashed = (ids ?? []).filter((id) => !stayed.includes(id));
		return trashed.length > 0 ? () => this.#takeBack(trashed) : null;
	}
}

/** Ask for `action` on `selection`; throws what the API refused. */
function begin({ ids, query, words }: BulkSelection, action: BulkAction): Promise<BulkOperation> {
	return unwrap(
		api.POST('/api/v1/documents/bulk', {
			params: { query: ids ? {} : query },
			body: { document_ids: ids, ...(ids || !words ? {} : { q: words }), action }
		})
	);
}

/**
 * The operation `id` once it ended, asked for every second; `onstate` hears how it stands
 * meanwhile. Null once `gone` says that nobody waits for it, and where the API refuses to say (the
 * operation is gone, the session another's), which is reported.
 */
async function endOf(
	id: string,
	gone: () => boolean,
	onstate: (operation: BulkOperation) => void = () => {}
): Promise<BulkOperation | null> {
	for (;;) {
		await new Promise((resolve) => setTimeout(resolve, POLL));
		if (gone()) return null;
		try {
			const operation = await unwrap(
				api.GET('/api/v1/documents/bulk/{id}', { params: { path: { id } } })
			);
			if (gone()) return null;
			if (operation.status === 'done' || operation.status === 'failed') return operation;
			onstate(operation);
		} catch (error) {
			if (gone()) return null;
			// A hiccup of the connection or the server restarting: ask again.
			if (isPassing(error)) continue;
			reportError(error);
			return null;
		}
	}
}

/** What restoring and deleting for good did to all they were for, in a sentence; null for the
 * other actions. */
function allDone({ kind, changed: count }: BulkOperation): string | null {
	if (kind === 'restore')
		return count === 1
			? m.trash_restored_count_one()
			: m.trash_restored_count({ count: formatNumber(count) });
	if (kind === 'purge')
		return count === 1
			? m.trash_purged_count_one()
			: m.trash_purged_count({ count: formatNumber(count) });
	return null;
}
