// What the layout spec (`e2e/layout.spec.ts`) measures "in every area", against the pages under
// `src/routes` and the tabs of the pages that have them: each page and each tab is measured once,
// or stands in `NOT_MEASURED` with why. The spec is read as text (`PATHS`, `madePaths()`), so this
// runs without a browser.
import { describe, expect, it } from 'vitest';
import { TABS as DOCUMENT_TABS } from '#lib/document-view.ts';
import { INBOX_TABS } from '#lib/inbox-view.ts';
import { MASTER_TABS } from '#lib/master-tabs.ts';
import { SETTINGS_TABS } from '#lib/profile.ts';
import { SYSTEM_TABS } from '#lib/system.ts';
import spec from './e2e/layout.spec.ts?raw';
import { components } from './sources.ts';

/** The pages and tabs the spec does not measure, each with why. This list may only shrink: a
 * page the spec comes to measure leaves it. */
const NOT_MEASURED = new Map([
	['/ui/login', 'the sign-in, before every area; the spec signs in through it'],
	[
		'/ui/dev/components',
		'the living style guide, not an area of the app; `visual.spec.ts` takes its images'
	],
	[
		'/ui/share',
		'shows what another app shared with the installed one, which the browser of the spec cannot'
	],
	['/ui/rules/[x]/versions/[x]', 'needs a rule with an earlier version; the spec makes none'],
	...INBOX_TABS.filter((tab) => tab !== 'review').map((tab) => [
		`/ui/inbox?tab=${tab}`,
		'the list of the inbox narrowed to one lane: the page and rows of `/ui/inbox`, and under ' +
			'`intervene` the button of `review`'
	])
] as [string, string][]);

const ROUTES = Object.fromEntries(
	Object.entries(components).filter(([path]) => /^\/src\/routes\/.*\/\+page\.svelte$/.test(path))
);

/** A page's address with each parameter as `[x]`: `/ui/rules/[x]/edit`. */
function pageOf(file: string): string {
	const path = file
		.replace(/^\/src\/routes/, '')
		.replace(/\/\+page\.svelte$/, '')
		.split('/')
		.filter((part) => !/^\(.+\)$/.test(part))
		.map((part) => (/^\[.+\]$/.test(part) ? '[x]' : part))
		.join('/');
	return `/ui${path}`;
}

const source = (page: string) =>
	Object.entries(ROUTES).find(([file]) => pageOf(file) === page)?.[1] ?? '';

/** The tabs of a page, by the parameter of its address; the first is the page without it. */
const TABBED: { page: string; param: string; tabs: readonly string[] }[] = [
	{ page: '/ui/system', param: 'tab', tabs: SYSTEM_TABS },
	{ page: '/ui/settings', param: 'tab', tabs: SETTINGS_TABS },
	{ page: '/ui/admin/master-data', param: 'tab', tabs: MASTER_TABS },
	{ page: '/ui/inbox', param: 'tab', tabs: ['', ...INBOX_TABS] },
	{ page: '/ui/documents/[x]', param: 'tab', tabs: DOCUMENT_TABS },
	{
		page: '/ui/admin/users',
		param: 'tab',
		tabs: [...source('/ui/admin/users').matchAll(/tabLink\('([\w-]+)'\)/g)].map(([, tab]) => tab)
	},
	{
		page: '/ui/rules',
		param: 'kind',
		tabs: [...source('/ui/rules').matchAll(/value: '([\w-]+)', label: m\.rules_kind_/g)].map(
			([, kind]) => kind
		)
	}
];

/** The text of `from` up to the first `to` after it. */
function between(text: string, from: string, to: string): string {
	const start = text.indexOf(from);
	expect(start, from).toBeGreaterThan(-1);
	return text.slice(start, text.indexOf(to, start));
}

/** Every address the spec visits to measure: `PATHS`, then `madePaths()` with each id as `[x]`. */
const MEASURED = [
	...between(spec, 'const PATHS = [', '];').matchAll(/'([^']+)'/g),
	...between(spec, 'function madePaths(): string[] {', '\n}\n').matchAll(/[`']([^`']+)[`']/g)
].map(([, address]) => address.replace(/\$\{[^}]+\}/g, '[x]'));

/** What an address shows: its page, and the tab where the page has tabs (the first as none). */
function viewOf(address: string): string {
	const [path, query = ''] = address.split('?');
	const page = path.length > 4 ? path.replace(/\/$/, '') : '/ui';
	const tabbed = TABBED.find((entry) => entry.page === page);
	const tab = new URLSearchParams(query).get(tabbed?.param ?? '') ?? '';
	return tabbed && tab !== '' && tab !== tabbed.tabs[0] ? `${page}?${tabbed.param}=${tab}` : page;
}

const PAGES = Object.keys(ROUTES).map(pageOf);
const VIEWS = [
	...PAGES,
	...TABBED.flatMap(({ page, param, tabs }) =>
		tabs.slice(1).map((tab) => `${page}?${param}=${tab}`)
	)
];

describe('the layout spec', () => {
	it('reads the pages, the tabs and what the spec measures', () => {
		expect(PAGES.length).toBeGreaterThanOrEqual(30);
		expect(MEASURED.length).toBeGreaterThanOrEqual(40);
		for (const { page, tabs } of TABBED) {
			expect(PAGES, page).toContain(page);
			expect(tabs.length, page).toBeGreaterThanOrEqual(2);
		}
		expect(viewOf('/ui/system?tab=jobs')).toBe('/ui/system');
		expect(viewOf('/ui/documents/[x]?tab=processing')).toBe('/ui/documents/[x]?tab=processing');
	});

	it('measures every page and every tab, but those listed with why', () => {
		const measured = new Set(MEASURED.map(viewOf));
		expect(VIEWS.filter((view) => !measured.has(view) && !NOT_MEASURED.has(view))).toEqual([]);
	});

	it('measures each page and tab once', () => {
		const views = MEASURED.filter((address) => !/[?&](?!tab=|kind=)/.test(address)).map(viewOf);
		expect(views.filter((view, at) => views.indexOf(view) !== at)).toEqual([]);
	});

	it('lists as not measured only pages and tabs the app has and the spec does not measure', () => {
		const measured = new Set(MEASURED.map(viewOf));
		expect([...NOT_MEASURED.keys()].filter((view) => !VIEWS.includes(view))).toEqual([]);
		expect([...NOT_MEASURED.keys()].filter((view) => measured.has(view))).toEqual([]);
	});
});
