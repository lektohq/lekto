/**
 * What an event of a document means for a list of documents (the documents list, the inbox):
 * the list reads itself anew. For an event about a node of the document's graph (`NODE_EVENTS`:
 * started, completed, deferred, delegated) only a list that shows the document reads its rows
 * again, and no count, facet or lens number is asked for. Every other event (received, updated,
 * filed, lane changed, deleted) reads the numbers too.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
import { NODE_EVENTS, type DocumentEvent } from '#lib/events.svelte.ts';

/** `none`: the list stays; `rows`: its rows are read again; `all`: its numbers too. */
export type ListRefresh = 'none' | 'rows' | 'all';

export function listRefresh(
	event: Pick<DocumentEvent, 'type' | 'document_id'>,
	shown: (documentId: string) => boolean
): ListRefresh {
	if (!NODE_EVENTS.has(event.type)) return 'all';
	return shown(event.document_id) ? 'rows' : 'none';
}
