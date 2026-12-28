/**
 * The inbox page: its tabs, as they stand in the URL (`?tab=`) and in the bar.
 */
import { PAGES, tabLink, tabFrom, type Params } from '#lib/addresses.ts';
import type { components } from '#lib/api/schema.ts';
import { everyOf } from '#lib/every-of.ts';
import type { InboxSummary } from '#lib/inbox.svelte.ts';
import { m } from '#lib/paraglide/messages.js';

export type InboxTab = components['schemas']['InboxTab'];
export type InboxItem = components['schemas']['InboxItemOut'];

/** The tabs after "all" (everything open), in their order. */
export const INBOX_TABS = everyOf<InboxTab>()(['new', 'review', 'intervene', 'processing', 'done']);

/** What a tab is called, and how many documents it holds. */
interface TabLook {
	label: typeof m.inbox_all;
	count: (summary: InboxSummary) => number;
}

const LOOKS: Record<InboxTab, TabLook> = {
	new: { label: m.inbox_new, count: (summary) => summary.new },
	review: { label: m.inbox_review, count: (summary) => summary.review },
	intervene: { label: m.inbox_intervene, count: (summary) => summary.intervene },
	processing: { label: m.inbox_processing, count: (summary) => summary.processing },
	done: { label: m.inbox_done, count: (summary) => summary.done }
};

/** The bar of tabs in the order of their keys, "all" (null) first. */
export const TAB_BAR: readonly (TabLook & { tab: InboxTab | null })[] = [
	{ tab: null, label: m.inbox_all, count: (summary) => summary.open },
	...INBOX_TABS.map((tab) => ({ tab, ...LOOKS[tab] }))
];

/** The tab a URL names; null for all that is open (none, or an unknown one). */
export function inboxTabOf(params: Params): InboxTab | null {
	return tabFrom(params, INBOX_TABS, null);
}

/** The address of a tab of the inbox; null: all that is open. */
export function inboxTabHref(tab: InboxTab | null): string {
	return tab ? `${PAGES.inbox}${tabLink(tab)}` : PAGES.inbox;
}
