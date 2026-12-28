/**
 * Where "back" leads from a document (web/DESIGN.md, "Navigation between list and detail"): the
 * document list as it was left, with its lens, filters, sort and layout, which live in its URL,
 * and its words, which live in the history entry (`lib/words.ts`), as does the sort where the URL
 * names none, at the place it was left at
 * (`lib/list-place.svelte.ts`); the inbox at its place too, the focus on the document one comes
 * back from. Kept in memory for this tab; after a reload the way back is the bare list.
 */
import { PAGES } from '#lib/addresses.ts';
import { gotoWithState } from '#lib/held-state.ts';
import type { Place } from '#lib/list-place.svelte.ts';

/** The document list as it shows: its URL, its words, whether it searched by them alone
 * (`SearchNote.ratio`), and its sort where the URL names none. */
export interface ShownList {
	url: string;
	words: string;
	wordsOnly?: boolean;
	sort?: string;
}

let documents = $state.raw<ShownList | null>(null);
const places = $state<{ documents: Place | null; inbox: Place | null }>({
	documents: null,
	inbox: null
});

/** The document shown last, with the documents of the list it was opened from in their order,
 * as far as it knows them. */
export interface LeftDocument {
	id: string;
	order: readonly string[];
}

let left: LeftDocument | null = null;

export const returnTo = {
	/** The document list as it was left, or the bare list. */
	get documents(): string {
		return documents?.url ?? PAGES.documents;
	},
	/** The list as it was left; null before the list was shown in this tab (after a reload):
	 * then a document knows no neighbours there (`lib/list-places.ts`). */
	get list(): ShownList | null {
		return documents;
	},
	/** The history entry of the way back: the words the list searched for, its sort, and where
	 * one stood in it. */
	get state(): App.PageState {
		return {
			words: documents?.words ?? '',
			...(documents?.sort && { sort: documents.sort }),
			...(places.documents && { place: places.documents })
		};
	},
	/** The history entry of the way back to the inbox: where one stood in it. */
	get inboxState(): App.PageState {
		return places.inbox ? { place: places.inbox } : {};
	},
	/** A list remembers where one stands in it when one leaves it. */
	rememberPlace(list: 'documents' | 'inbox', place: Place): void {
		places[list] = place;
	},
	/** A document remembers itself as it shows, with its list's documents in their order: back in
	 * the list the focus stands on it (`ListPlace`). */
	rememberDocument(id: string, order: readonly string[]): void {
		left = { id, order };
	},
	/** The document shown last, once: the list that opens next takes it. */
	takeDocument(): LeftDocument | null {
		const taken = left;
		left = null;
		return taken;
	},
	/** The list remembers itself whenever it shows something else. */
	rememberDocuments(
		url: { pathname: string; search: string },
		shown: Omit<ShownList, 'url'>
	): void {
		documents = { url: url.pathname + url.search, ...shown };
	},
	/** Back to the list as it was left. */
	goDocuments(): Promise<void> {
		return gotoWithState(this.documents, this.state);
	},
	/** Back to the inbox as it was left. */
	goInbox(): Promise<void> {
		return gotoWithState(PAGES.inbox, this.inboxState);
	}
};
