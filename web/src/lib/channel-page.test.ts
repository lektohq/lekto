// The frame of the pages of a channel (`ChannelPage`), once over every page that builds on it:
// the tip of the log, a channel that is not there or comes back on trying again, the log read
// anew at the end of a run and after a break of the event stream, a run on demand, the way out
// after deleting it. What a page shows of its own items stays in its own test.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { Component } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { events } from '#lib/events.svelte.ts';
import type { FolderFile } from '#lib/folder-log.ts';
import { formatNumber } from '#lib/i18n.ts';
import type { MailItem } from '#lib/mail-log.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, noContent, notFound, problem, type Routes } from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

/** A page of a channel: where it is, what its API answers, what it says. */
interface ChannelPageCase {
	name: string;
	/** The page's file, as `import.meta.glob` names it. */
	file: string;
	page: () => Promise<{ default: Component }>;
	address: string;
	id: string;
	/** The channel's path in the API; its log below it. */
	path: string;
	logPath: string;
	channel: () => unknown;
	/** The name of the channel, as its dialog names it. */
	channelName: string;
	/** An item of its log, and the text its row shows. */
	item: unknown;
	itemText: string;
	notFound: () => Response;
	notFoundText: () => string;
	logTitle: () => string;
	tipText: (kept: string) => string;
	runLabel: () => string;
	runPath: string;
	/** The event that tells a run of the channel `id` ended. */
	ended: (id: string) => [type: string, data: object];
	deleteTitle: (name: string) => string;
	/** What its dialog asks for besides the channel. */
	dialog: Routes;
}

const MAIL: MailItem = {
	id: 'mail-1',
	folder: 'INBOX',
	subject: 'Rechnung Oktober',
	sender: 'stadtwerke@example.test',
	sent_at: null,
	arrived_at: '2026-11-04T09:00:00Z',
	fetched_at: '2026-11-04T09:05:00Z',
	size: 2048,
	outcome: 'taken',
	reason: null,
	rule: 'Rechnungen',
	rule_id: 'r1',
	decided_at: '2026-11-04T09:05:00Z',
	later: false,
	documents: [{ id: 'doc-1', title: 'Stadtwerke – Oktober' }],
	documents_hidden: 0,
	steps: [],
	gone_at: null,
	forgotten: false,
	waiting: false,
	next_rule: null
};

const FILE: FolderFile = {
	id: 'r1',
	path: 'post/scan.pdf',
	subfolder: 'post',
	filename: 'scan.pdf',
	size: 1200,
	modified_at: '2026-12-09T08:59:00Z',
	file_type: 'pdf',
	outcome: 'taken',
	reason: null,
	rule: 'Post',
	rule_id: 'p1',
	read_at: '2026-12-09T09:00:00Z',
	decided_at: '2026-12-09T09:00:00Z',
	later: false,
	document: { id: 'doc-1', title: 'Stadtwerke – Dezember' },
	document_hidden: false,
	after: 'moved',
	moved_to: 'done/post/scan.pdf',
	gone_at: null,
	waiting: false,
	leaving: false,
	next_rule: null
};

/** Every page that builds on `ChannelPage`; a new one joins here. */
const PAGES: ChannelPageCase[] = [
	{
		name: 'a mailbox',
		file: '/src/routes/(app)/system/mailboxes/[id]/+page.svelte',
		page: () => import('../routes/(app)/system/mailboxes/[id]/+page.svelte'),
		address: '/ui/system/mailboxes/m1',
		id: 'm1',
		path: '/api/v1/mailboxes/m1',
		logPath: '/api/v1/mailboxes/m1/mails',
		channel: () => mailboxOf(),
		channelName: mailboxOf().name,
		item: MAIL,
		itemText: 'Rechnung Oktober',
		notFound: () => notFound('mailbox', 'm1'),
		notFoundText: m.mailbox_not_found,
		logTitle: m.mailbox_log,
		tipText: (kept) => m.mailbox_log_info({ kept }),
		runLabel: m.mailbox_fetch,
		runPath: '/api/v1/mailboxes/m1/fetch',
		ended: (id) => ['mailbox.fetched', { mailbox_id: id }],
		deleteTitle: (name) => m.mailbox_delete_title({ name }),
		dialog: { 'GET /api/v1/users': () => [], 'GET /api/v1/document-types': () => [] }
	},
	{
		name: 'an intake folder',
		file: '/src/routes/(app)/system/folders/[id]/+page.svelte',
		page: () => import('../routes/(app)/system/folders/[id]/+page.svelte'),
		address: '/ui/system/folders/f1',
		id: 'f1',
		path: '/api/v1/intake-folders/f1',
		logPath: '/api/v1/intake-folders/f1/files',
		channel: () => folderOf(),
		channelName: folderOf().name,
		item: FILE,
		itemText: 'scan.pdf',
		notFound: () => notFound('intake folder', 'f1'),
		notFoundText: m.folder_not_found,
		logTitle: m.mailbox_log,
		tipText: (kept) => m.folder_log_info({ kept }),
		runLabel: m.folder_scan,
		runPath: '/api/v1/intake-folders/f1/scan',
		ended: (id) => ['intake_folder.scanned', { folder_id: id }],
		deleteTitle: (name) => m.folder_delete_title({ name }),
		dialog: { 'GET /api/v1/users': () => [] }
	}
];

const summaryOf = (kept = 500) => ({ counts: { taken: 1 }, rules: [], waiting: [], kept });

/** The page's API: the channel, its log with one item, its summary; `routes` in their place. */
function apiFor(page: ChannelPageCase, routes: Routes = {}) {
	return fakeApi({
		[`GET ${page.path}`]: () => page.channel(),
		[`GET ${page.logPath}`]: () => ({ items: [page.item], total: 1, next_offset: null }),
		[`GET ${page.logPath}/summary`]: () => summaryOf(),
		...routes
	});
}

describe('the pages that build on ChannelPage', () => {
	it('are each in the table', () => {
		const sources = import.meta.glob<string>('/src/routes/**/+page.svelte', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		expect(Object.keys(sources).length).toBeGreaterThan(20);
		const built = Object.entries(sources)
			.filter(([, source]) => /\bnew ChannelPage\b/.test(source))
			.map(([file]) => file);
		expect(built.length).toBeGreaterThanOrEqual(2);
		expect(built.sort()).toEqual(PAGES.map((page) => page.file).sort());
	});
});

describe.each(PAGES)('the page of $name', (page) => {
	let Page: Component;

	beforeEach(async () => {
		Page = (await page.page()).default;
		signIn('admin');
		goTo(page.address, { id: page.id });
	});

	afterEach(() => {
		events.stop();
		events.generation = 0;
		session.clear();
		localStorage.clear();
	});

	const tip = () => screen.queryByRole('button', { name: m.hint_about({ name: page.logTitle() }) });
	const channelReads = (api: ReturnType<typeof fakeApi>) =>
		calls(api).filter((call) => call === `GET ${page.path}`);
	const logReads = (api: ReturnType<typeof fakeApi>) =>
		calls(api).filter((call) => call.startsWith(`GET ${page.logPath}?`));

	it('names in the log’s tip as many kept items as the API', async () => {
		const api = apiFor(page, { [`GET ${page.logPath}/summary`]: () => summaryOf(300) });
		vi.stubGlobal('fetch', api);
		render(Page);
		const button = await screen.findByRole('button', {
			name: m.hint_about({ name: page.logTitle() })
		});
		await userEvent.setup().click(button);
		expect(await screen.findByText(page.tipText(formatNumber(300)))).toBeTruthy();
	});

	it('has no tip while the summary is not there', async () => {
		const api = apiFor(page, { [`GET ${page.logPath}/summary`]: () => new Promise(() => {}) });
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByText(page.logTitle())).toBeTruthy();
		expect(tip()).toBeNull();
	});

	it('shows one problem for a channel that is not there, and asks for no log', async () => {
		const api = fakeApi({ [`GET ${page.path}`]: () => page.notFound() });
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.getAllByRole('alert')).toHaveLength(1);
		// In the page's own words, and no "Try again".
		expect(screen.getByText(page.notFoundText())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		expect(screen.queryByText(page.logTitle())).toBeNull();
		expect(screen.queryByRole('table')).toBeNull();
		expect(calls(api).filter((call) => call.startsWith(`GET ${page.logPath}`))).toEqual([]);
	});

	it('loads the log too when trying again brought the channel', async () => {
		let down = true;
		const api = apiFor(page, {
			[`GET ${page.path}`]: () => (down ? problem(503) : page.channel())
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('alert');
		expect(calls(api).filter((call) => call.startsWith(`GET ${page.logPath}`))).toEqual([]);
		down = false;
		await userEvent.setup().click(screen.getByRole('button', { name: m.retry() }));
		const table = await screen.findByRole('table');
		expect(within(table).getByText(page.itemText)).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('reads the channel and its log again when a run of it ends, not when one of another does', async () => {
		const send = streamEvents();
		const api = apiFor(page);
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		expect(logReads(api)).toHaveLength(1);
		send(...page.ended(`${page.id}-other`));
		await settled();
		expect(logReads(api)).toHaveLength(1);
		send(...page.ended(page.id));
		await waitFor(() => expect(logReads(api)).toHaveLength(2));
		expect(channelReads(api)).toHaveLength(2);
	});

	it('reads the channel and its log again after a break of the stream', async () => {
		const api = apiFor(page);
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		await settled();
		expect(channelReads(api)).toHaveLength(1);
		expect(logReads(api)).toHaveLength(1);
		events.generation += 1;
		await waitFor(() => expect(logReads(api)).toHaveLength(2));
		expect(channelReads(api)).toHaveLength(2);
	});

	it('loads once when it opens after the stream broke before', async () => {
		events.generation = 2; // two reconnects on earlier pages
		const api = apiFor(page);
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		await settled();
		expect(channelReads(api)).toHaveLength(1);
		expect(logReads(api)).toHaveLength(1);
	});

	it('starts a run on demand', async () => {
		const api = apiFor(page, {
			[`POST ${page.runPath}`]: () => new Response(null, { status: 202 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: page.runLabel() })[0]);
		await waitFor(() => expect(calls(api)).toContain(`POST ${page.runPath}`));
	});

	it('goes back to the intake channels after deleting the channel in its dialog, as from its head', async () => {
		let gone = false;
		const api = apiFor(page, {
			[`GET ${page.path}`]: () => (gone ? page.notFound() : page.channel()),
			...page.dialog,
			[`DELETE ${page.path}`]: () => {
				gone = true;
				return noContent();
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.edit_do() }));
		const dialog = await screen.findByRole('dialog');
		await user.click(
			within(dialog).getByRole('button', { name: page.deleteTitle(page.channelName) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/system?tab=intake'));
		// Not on the page of a channel that is gone.
		expect(screen.queryByText(page.notFoundText())).toBeNull();
	});
});
