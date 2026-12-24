/**
 * The inbox page: its tabs as they stand in the URL (`?tab=`).
 */
import { PAGES, tabLink, tabFrom, type Params } from '#lib/addresses.ts';
import type { components } from '#lib/api/schema.ts';
import { everyOf } from '#lib/every-of.ts';

export type InboxTab = components['schemas']['InboxTab'];
export type InboxItem = components['schemas']['InboxItemOut'];

/** The tabs after "all" (everything open), in their order. */
export const INBOX_TABS = everyOf<InboxTab>()(['new', 'review', 'intervene', 'processing', 'done']);

/** The tab a URL names; null for all that is open (none, or an unknown one). */
export function inboxTabOf(params: Params): InboxTab | null {
	return tabFrom(params, INBOX_TABS, null);
}

/** The address of a tab of the inbox; null: all that is open. */
export function inboxTabHref(tab: InboxTab | null): string {
	return tab ? `${PAGES.inbox}${tabLink(tab)}` : PAGES.inbox;
}
