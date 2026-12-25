/**
 * An action on many documents as the page follows it (`POST /documents/bulk`, then its state
 * every second until it is done or failed). The page owns the run, not the bar that shows it.
 * `stop()` ends the following; a poll in flight changes nothing after it.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { toast } from 'svelte-sonner';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import type { apiQuery } from '#lib/filters.ts';
import { bulkResult } from '#lib/bulk.ts';
import { isPassing, reportError } from '#lib/errors.ts';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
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

/** How long between two polls of a running operation. */
export const POLL = 1000;

export class BulkRun {
	/** The operation while it runs; null between actions. */
	operation = $state<BulkOperation | null>(null);
	/** The finished operation whose skipped documents are shown ("Details"). */
	skipped = $state<BulkOperation | null>(null);
	/** The last action that skipped documents, until the next one starts: the bar keeps its
	 * "Details". */
	last = $state<BulkOperation | null>(null);
	#stopped = false;
	#timer: ReturnType<typeof setTimeout> | undefined;
	#ondone: (taken: readonly string[] | null) => void;
	// The documents of the running action by id, if it took them so: deleting them is undone.
	#ids: string[] | null = null;

	/** `ondone` hears of an action that ended, with the documents it took by id (null: by a
	 * filter): the list loads again. */
	constructor(ondone: (taken: readonly string[] | null) => void) {
		this.#ondone = ondone;
	}

	/** An action runs: the bar stays, with how far it has come, until it ends. */
	get busy(): boolean {
		return this.operation !== null;
	}

	/** Start `action` on `selection` and follow it until it ends. Throws what the API refused. */
	async start(selection: BulkSelection, action: BulkAction): Promise<void> {
		const { ids, query, words } = selection;
		const operation = await unwrap(
			api.POST('/api/v1/documents/bulk', {
				params: { query: ids ? {} : query },
				body: { document_ids: ids, ...(ids || !words ? {} : { q: words }), action }
			})
		);
		if (this.#stopped) return;
		this.last = null;
		this.operation = operation;
		this.#ids = ids;
		this.#follow(operation.id);
	}

	/** Stop following: no poll changes the state after this (the page is left). */
	stop(): void {
		this.#stopped = true;
		clearTimeout(this.#timer);
	}

	#follow(id: string): void {
		this.#timer = setTimeout(async () => {
			if (this.#stopped) return;
			try {
				const operation = await unwrap(
					api.GET('/api/v1/documents/bulk/{id}', { params: { path: { id } } })
				);
				if (this.#stopped) return;
				this.operation = operation;
				if (operation.status === 'done' || operation.status === 'failed') {
					this.#finish(operation);
					return;
				}
			} catch (error) {
				// A hiccup of the connection or the server restarting: ask again. What the API
				// refuses (the operation is gone, the session another's) is reported and ends the
				// following; the list loads again.
				if (!isPassing(error)) {
					if (this.#stopped) return;
					this.operation = null;
					reportError(error);
					this.#ondone(this.#ids);
					return;
				}
			}
			if (!this.#stopped) this.#follow(id);
		}, POLL);
	}

	#finish(operation: BulkOperation): void {
		this.operation = null;
		this.last = operation.skipped.length > 0 ? operation : null;
		const result = bulkResult(operation);
		if (operation.status === 'failed') {
			toast.error(m.bulk_failed(), { description: result });
		} else if (operation.kind === 'delete' && operation.changed > 0) {
			// Those that went to the trash have their way there and back, also where others did
			// not: the bar keeps the "Details" of the skipped (`last`).
			this.#trashed(operation);
		} else if (operation.skipped.length > 0) {
			toast.warning(result, {
				description: m.bulk_skipped({ count: formatNumber(operation.skipped.length) }),
				action: { label: m.bulk_details(), onClick: () => (this.skipped = operation) }
			});
		} else {
			toast.success(done(operation) ?? result);
		}
		this.#ondone(this.#ids);
	}

	/** Deleted: in the trash, with the way there and, for documents chosen by id, back; the
	 * skipped ones, which did not go there, stay out of it. */
	#trashed(operation: BulkOperation): void {
		const skipped = operation.skipped.map((entry) => entry.document_id);
		const ids = this.#ids?.filter((id) => !skipped.includes(id)) ?? null;
		trashedToast({
			count: operation.changed,
			description:
				skipped.length > 0 ? m.bulk_skipped({ count: formatNumber(skipped.length) }) : undefined,
			undo: ids && ids.length > 0 ? () => this.start({ ids, query: {} }, { kind: 'restore' }) : null
		});
	}
}

/** What restoring and deleting for good did, in their words; null for the other actions. */
function done(operation: BulkOperation): string | null {
	const count = operation.changed;
	if (operation.kind === 'restore')
		return count === 1
			? m.trash_restored_count_one()
			: m.trash_restored_count({ count: formatNumber(count) });
	if (operation.kind === 'purge')
		return count === 1
			? m.trash_purged_count_one()
			: m.trash_purged_count({ count: formatNumber(count) });
	return null;
}
