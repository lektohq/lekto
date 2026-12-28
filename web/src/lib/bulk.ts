/**
 * Changing many documents at once (`DocumentsBulkBar`): how the count reads, what an action
 * did, and when reprocessing warns about the model.
 */

import type { components } from '#lib/api/schema.ts';
import { usageLabel } from '#lib/components/UsageCount.svelte';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';

type Operation = components['schemas']['BulkOperationOut'];

/** The most documents one action takes, as the API takes it (mirrors `MAX_DOCUMENTS` in
 * `backend/src/lekto/core/domain/bulk.py`). */
export const MAX_DOCUMENTS = 10_000;
/** The most documents chosen one by one that an action takes, as the API takes their ids
 * (`document_ids` of `BulkRequest`); every hit of a search and filters goes without ids. */
export const MAX_CHOSEN = 500;
/** The most hits a search by words reaches (mirrors `MAX_HITS` in
 * `backend/src/lekto/core/ports/search_index.py`). */
export const MAX_HITS = 1_000;
/** Calls of the language model per document from its step on: the proposal and the facts. */
export const MODEL_CALLS = 2;
/** Documents above which reprocessing from the model's step says what it costs. */
export const WARN_ABOVE = 15;

/** "1 Dokument", "1.234 Dokumente", as the master data count theirs. */
export function bulkDocuments(count: number): string {
	return usageLabel(count);
}

/** What an action did: restored, deleted for good, or changed and those that were so already. */
export function bulkResult({ kind, changed: count, unchanged }: Operation): string {
	const changed = formatNumber(count);
	if (kind === 'restore') return m.bulk_restored({ changed });
	if (kind === 'purge') return m.bulk_purged({ changed });
	const done = m.bulk_done({ changed });
	if (unchanged === 0) return done;
	return `${done} ${
		unchanged === 1 ? m.bulk_unchanged_one() : m.bulk_unchanged({ count: formatNumber(unchanged) })
	}`;
}
