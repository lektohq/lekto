/**
 * The addresses of the app's pages: what one page writes into a link and another reads from it
 * stands here once. What a page alone reads and writes (the filters of the list, the views of a
 * document) stays with that page's module.
 */
import { BASE } from '#lib/base.ts';
import type { MasterTab } from '#lib/master-tabs.ts';
import type { SettingsTab } from '#lib/profile.ts';
import type { SystemTab } from '#lib/system.ts';

/** What a parameter is read from. */
export type Params = Pick<URLSearchParams, 'get'>;

/** The areas as others link to them, without a tab or a choice. */
export const PAGES = {
	inbox: `${BASE}/inbox`,
	documents: `${BASE}/documents`,
	trash: `${BASE}/documents/trash`,
	rules: `${BASE}/rules`,
	webhooks: `${BASE}/webhooks`
} as const;

const withParams = (path: string, params: Record<string, string>): string => {
	const query = new URLSearchParams(params).toString();
	return query ? `${path}?${query}` : path;
};

/** The tab `params` name (`?tab=`), one of `tabs`; else `fallback`. */
export function tabFrom<Tab extends string, Fallback>(
	params: Params,
	tabs: readonly Tab[],
	fallback: Fallback
): Tab | Fallback {
	const wanted = params.get('tab');
	return tabs.find((tab) => tab === wanted) ?? fallback;
}

/** Another tab of the page one is on, with `more` for its list. */
export function tabLink(tab: string, more: Record<string, string> = {}): string {
	return withParams('', { tab, ...more });
}

export const systemHref = (tab: SystemTab): string => `${BASE}/system${tabLink(tab)}`;
export const settingsHref = (tab: SettingsTab): string => `${BASE}/settings${tabLink(tab)}`;

/** A tab of the master data, its list filtered by `more` (`group`, `topic`). */
export const masterDataHref = (tab: MasterTab, more: Record<string, string> = {}): string =>
	`${BASE}/admin/master-data${tabLink(tab, more)}`;

export const mailboxHref = (id: string): string => `${BASE}/system/mailboxes/${id}`;
export const intakeFolderHref = (id: string): string => `${BASE}/system/folders/${id}`;

/** Where a document was opened from: its neighbours are the inbox's or the list's. */
export type Origin = 'inbox' | 'list';
const ORIGINS: readonly Origin[] = ['inbox', 'list'];

export function documentHref(id: string, origin: Origin | null = null): string {
	return withParams(`${PAGES.documents}/${encodeURIComponent(id)}`, origin ? { from: origin } : {});
}

export function originOf(params: Params): Origin | null {
	const from = params.get('from');
	return ORIGINS.find((origin) => origin === from) ?? null;
}

/** The intake channels with rules of their own; the rules of the documents have none (null). */
const RULE_CHANNELS = ['mail', 'folder'] as const;
export type RuleChannelKind = (typeof RULE_CHANNELS)[number];

const rulesOf = (channel: RuleChannelKind | null) =>
	channel ? `${PAGES.rules}/${channel}` : PAGES.rules;

export function rulesHref(channel: RuleChannelKind | null = null): string {
	return withParams(PAGES.rules, channel ? { kind: channel } : {});
}

/** The channel whose rules the list shows. */
export function ruleChannelOf(params: Params): RuleChannelKind | null {
	const kind = params.get('kind');
	return RULE_CHANNELS.find((channel) => channel === kind) ?? null;
}

/** A new rule, its form filled in by `more`. */
export function newRuleHref(
	channel: RuleChannelKind | null = null,
	more: Record<string, string> = {}
): string {
	return withParams(`${rulesOf(channel)}/new`, more);
}

export function ruleHref(id: string, channel: RuleChannelKind | null = null): string {
	return `${rulesOf(channel)}/${id}`;
}

export function ruleEditHref(id: string, channel: RuleChannelKind | null = null): string {
	return `${ruleHref(id, channel)}/edit`;
}

export const ruleVersionHref = (id: string, version: number): string =>
	`${ruleHref(id)}/versions/${version}`;

export function ruleApplyHref(id: string, channel: RuleChannelKind | null = null): string {
	return `${ruleHref(id, channel)}/apply`;
}

/** Applying a rule right after it was saved, switched off. */
export function savedRuleHref(id: string, channel: RuleChannelKind | null = null): string {
	return withParams(ruleApplyHref(id, channel), { saved: '1' });
}

export const justSaved = (params: Params): boolean => params.get('saved') === '1';

export const webhookHref = (id: string): string => `${PAGES.webhooks}/${id}`;
export const webhookEditHref = (id: string): string => `${webhookHref(id)}/edit`;
export const NEW_WEBHOOK = `${PAGES.webhooks}/new`;
