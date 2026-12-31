// The frame of the pages of a channel with a log (`ChannelPage`), once over every page that builds
// on it: a channel that is not there or comes back on trying again, late answers for the channel
// before, the log narrowed and read anew after a break of the event stream, the way out after
// deleting it. For the intake channels besides: the tip of the log, a run on demand and its end,
// their dialog. What a page shows of its own items stays in its own test.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { Component } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { events } from '#lib/events.svelte.ts';
import type { FolderFile } from '#lib/folder-log.ts';
import { formatNumber } from '#lib/i18n.ts';
import type { MailItem } from '#lib/mail-log.ts';
import { m } from '#lib/paraglide/messages.js';
import { type Reason, reasonText } from '#lib/reasons.ts';
import { session } from '#lib/session.svelte.ts';
import {
	calls,
	fakeApi,
	held,
	holdReads,
	noContent,
	problem,
	type Routes,
	noAnswer
} from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { choose } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf, webhookOf, deliveryOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

/** A page of a channel: where it is, what its API answers, what it says. */
interface ChannelPageCase {
	name: string;
	/** The page's file, as `import.meta.glob` names it. */
	file: string;
	page: () => Promise<{ default: Component }>;
	/** The page of a channel is `<address>/<id>`, the list of channels where `back` says. */
	address: string;
	back: string;
	/** The channel is `<api>/c1` in the API, its log `<api>/c1/<items>`. */
	api: string;
	items: string;
	channel: (id: string, name: string) => object;
	/** An item of its log, and the text its row shows. */
	item: unknown;
	itemText: string;
	summary: object;
	notFoundText: () => string;
	logTitle: () => string;
	/** A view of the log besides the first, and what it asks for. */
	view: { label: () => string; query: string };
	/** The choice that narrows the log beside the views, one of its options, what it asks for. */
	filter: { label: () => string; value: string; query: string };
	deleteTitle: (name: string) => string;
	deleted: () => string;
}

/** An intake channel, which runs and has a dialog. */
interface IntakePageCase extends ChannelPageCase {
	tipText: (kept: string) => string;
	runLabel: () => string;
	runQueued: () => string;
	/** A run on demand is `POST <api>/c1/<run>`. */
	run: string;
	/** The event that tells a run of the channel `id` ended. */
	ended: (id: string) => [type: string, data: object];
	/** An item of its log that waits for a rule, and what the page says of it. */
	waiting: object;
	waitingText: () => string;
	/** Why Lekto took from it what to do without a rule. */
	fallback: Reason;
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

const DELIVERY = deliveryOf({ webhook_id: 'c1' });

const RULE = { id: 'r1', name: 'Post', enabled: true };

/** The pages of the intake channels; a new one joins here. */
const INTAKE: IntakePageCase[] = [
	{
		name: 'a mailbox',
		file: '/src/routes/(app)/system/mailboxes/[id]/+page.svelte',
		page: () => import('../routes/(app)/system/mailboxes/[id]/+page.svelte'),
		address: '/ui/system/mailboxes',
		back: '/ui/system?tab=intake',
		api: '/api/v1/mailboxes',
		items: 'mails',
		channel: (id, name) => mailboxOf({ id, name }),
		item: MAIL,
		itemText: 'Rechnung Oktober',
		summary: { counts: { taken: 1 }, rules: [RULE], waiting: [], kept: 300 },
		notFoundText: m.mailbox_not_found,
		logTitle: m.mailbox_log,
		view: { label: m.mailbox_view_taken, query: 'outcome=taken&outcome=nothing' },
		filter: { label: m.mailbox_rule_filter, value: 'r1', query: 'rule_id=r1' },
		deleteTitle: (name) => m.mailbox_delete_title({ name }),
		deleted: m.mailbox_deleted,
		tipText: (kept) => m.mailbox_log_info({ kept }),
		runLabel: m.mailbox_fetch,
		runQueued: m.mailbox_fetch_queued,
		run: 'fetch',
		ended: (id) => ['mailbox.fetched', { mailbox_id: id }],
		waiting: { rule: RULE, mails: 1 },
		waitingText: () =>
			m.mailbox_waiting_note_one({ rules: m.mailbox_waiting_rule({ name: 'Post', count: '1' }) }),
		fallback: reasonOf('mail_fallback_person_gone', { user: 'anna' }),
		dialog: { 'GET /api/v1/users': () => [], 'GET /api/v1/document-types': () => [] }
	},
	{
		name: 'an intake folder',
		file: '/src/routes/(app)/system/folders/[id]/+page.svelte',
		page: () => import('../routes/(app)/system/folders/[id]/+page.svelte'),
		address: '/ui/system/folders',
		back: '/ui/system?tab=intake',
		api: '/api/v1/intake-folders',
		items: 'files',
		channel: (id, name) => folderOf({ id, name }),
		item: FILE,
		itemText: 'scan.pdf',
		summary: { counts: { taken: 1 }, rules: [RULE], waiting: [], kept: 300 },
		notFoundText: m.folder_not_found,
		logTitle: m.mailbox_log,
		view: { label: m.mailbox_view_taken, query: 'outcome=taken' },
		filter: { label: m.mailbox_rule_filter, value: 'r1', query: 'rule_id=r1' },
		deleteTitle: (name) => m.folder_delete_title({ name }),
		deleted: m.folder_deleted,
		tipText: (kept) => m.folder_log_info({ kept }),
		runLabel: m.folder_scan,
		runQueued: m.folder_scan_queued,
		run: 'scan',
		ended: (id) => ['intake_folder.scanned', { folder_id: id }],
		waiting: { rule: RULE, files: 1 },
		waitingText: () =>
			m.folder_waiting_note_one({ rules: m.mailbox_waiting_rule({ name: 'Post', count: '1' }) }),
		fallback: reasonOf('folder_fallback_person_gone', { user: 'anna' }),
		dialog: { 'GET /api/v1/users': () => [] }
	}
];

/** Every page that builds on `ChannelPage`; a new one joins here or above. */
const PAGES: ChannelPageCase[] = [
	...INTAKE,
	{
		name: 'a webhook',
		file: '/src/routes/(app)/webhooks/[id]/+page.svelte',
		page: () => import('../routes/(app)/webhooks/[id]/+page.svelte'),
		address: '/ui/webhooks',
		back: '/ui/webhooks',
		api: '/api/v1/webhooks',
		items: 'deliveries',
		channel: (id, name) => webhookOf({ id, name }),
		item: DELIVERY,
		itemText: 'Stadtwerke – Abschlag',
		summary: {
			delivered: 1,
			retrying: 0,
			gave_up: 0,
			dropped: 0,
			event_types: ['document.filed'],
			kept_since: '2026-10-20T08:00:00Z'
		},
		notFoundText: m.webhook_not_found,
		logTitle: m.webhook_log,
		view: {
			label: m.delivery_view_problems,
			query: 'outcome=retrying&outcome=gave_up&outcome=dropped'
		},
		filter: {
			label: m.delivery_event,
			value: 'document.filed',
			query: 'event_type=document.filed'
		},
		deleteTitle: (name) => m.webhook_delete({ name }),
		deleted: m.webhook_deleted
	}
];

/** What the page shows first, and the channel it may move on to. */
const FIRST = { id: 'c1', name: 'Haushalt' };
const OTHER = { id: 'c2', name: 'Büro' };

/** The API of a channel: itself, its log with one item, its summary. */
function channelApi(page: ChannelPageCase, { id, name } = FIRST): Routes {
	return {
		[`GET ${page.api}/${id}`]: () => page.channel(id, name),
		[`GET ${page.api}/${id}/${page.items}`]: () => ({
			items: [page.item],
			total: 1,
			next_offset: null
		}),
		[`GET ${page.api}/${id}/${page.items}/summary`]: () => page.summary
	};
}

/** The API of the first channel, `routes` in place of its own, put in the page's place. */
function serve(page: ChannelPageCase, routes: Routes = {}) {
	const api = fakeApi({ ...channelApi(page), ...routes });
	vi.stubGlobal('fetch', api);
	return api;
}

type Api = ReturnType<typeof fakeApi>;

const move = (page: ChannelPageCase, { id } = FIRST) => goTo(`${page.address}/${id}`, { id });
/** How someone goes on from the page of the first channel before an answer is there. */
const WAYS_ON: [string, (page: ChannelPageCase, unmount: () => void) => void][] = [
	['left the page', (_, unmount) => unmount()],
	['went on to another channel', (page) => move(page, OTHER)]
];
const heading = (name: string) => screen.findByRole('heading', { level: 1, name });
const readsOf = (api: Api, start: string) =>
	calls(api).filter((call) => call.startsWith(`GET ${start}`));
const channelReads = (api: Api, page: ChannelPageCase) =>
	calls(api).filter((call) => call === `GET ${page.api}/c1`);
const logReads = (api: Api, page: ChannelPageCase) => readsOf(api, `${page.api}/c1/${page.items}?`);
const view = (label: string) => screen.getByRole('button', { name: new RegExp(`^${label}`) });

beforeEach(() => {
	signIn('admin');
	vi.mocked(goto).mockClear();
});

afterEach(() => {
	events.stop();
	events.generation = 0;
	session.clear();
});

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
		expect(built.length).toBeGreaterThanOrEqual(3);
		expect(built.sort()).toEqual(PAGES.map((page) => page.file).sort());
	});
});

describe.each(PAGES)('the page of $name', (page) => {
	let Page: Component;

	beforeEach(async () => {
		Page = (await page.page()).default;
		move(page);
	});

	it.each([404, 422])(
		'shows one problem without a retry for an address that names no channel (%i), and asks for no log',
		async (status) => {
			const api = serve(page, { [`GET ${page.api}/c1`]: () => problem(status) });
			render(Page);
			expect(await screen.findByRole('alert')).toBeTruthy();
			expect(screen.getAllByRole('alert')).toHaveLength(1);
			// In the page's own words, and no "Try again".
			expect(screen.getByText(page.notFoundText())).toBeTruthy();
			expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
			expect(screen.queryByText(page.logTitle())).toBeNull();
			expect(screen.queryByRole('table')).toBeNull();
			expect(readsOf(api, `${page.api}/c1/${page.items}`)).toEqual([]);
		}
	);

	it('loads the log too when trying again brought the channel', async () => {
		let down = true;
		const api = serve(page, {
			[`GET ${page.api}/c1`]: () => (down ? problem(500) : page.channel('c1', FIRST.name))
		});
		render(Page);
		await screen.findByRole('alert');
		expect(readsOf(api, `${page.api}/c1/${page.items}`)).toEqual([]);
		down = false;
		await userEvent.setup().click(screen.getByRole('button', { name: m.retry() }));
		const table = await screen.findByRole('table');
		expect(within(table).getByText(page.itemText)).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it.each([
		['the channel', () => page.channel('c1', FIRST.name)],
		['a problem', () => problem(404)]
	])('drops a late answer for the channel before: %s', async (_, late) => {
		const { promise, resolve } = Promise.withResolvers<unknown>();
		const api = serve(page, { ...channelApi(page, OTHER), [`GET ${page.api}/c1`]: () => promise });
		render(Page);
		await waitFor(() => expect(channelReads(api, page)).toHaveLength(1));
		move(page, OTHER);
		await heading(OTHER.name);
		await screen.findByRole('table');
		resolve(late());
		await settled();
		expect(await heading(OTHER.name)).toBeTruthy();
		expect(screen.getByRole('table')).toBeTruthy();
		expect(screen.queryByText(page.notFoundText())).toBeNull();
		// No log of the one before, and the one shown not read again for it.
		expect(readsOf(api, `${page.api}/c1/${page.items}`)).toEqual([]);
		expect(readsOf(api, `${page.api}/c2/${page.items}?`)).toHaveLength(1);
	});

	it('keeps the problem of the channel shown when the one before answers late', async () => {
		const { promise, resolve } = Promise.withResolvers<unknown>();
		const api = serve(page, {
			[`GET ${page.api}/c1`]: () => promise,
			[`GET ${page.api}/c2`]: () => problem(404)
		});
		render(Page);
		await waitFor(() => expect(channelReads(api, page)).toHaveLength(1));
		move(page, OTHER);
		await screen.findByText(page.notFoundText());
		resolve(page.channel('c1', FIRST.name));
		await settled();
		expect(screen.getByText(page.notFoundText())).toBeTruthy();
		expect(screen.queryByText(FIRST.name)).toBeNull();
	});

	it('narrows the log by a view and a choice, from its first page, and starts over with another channel', async () => {
		const api = serve(page, {
			...channelApi(page, OTHER),
			[`GET ${page.api}/c1/${page.items}`]: () => ({
				items: [page.item],
				total: 60,
				next_offset: 25
			})
		});
		render(Page);
		await screen.findByRole('table');
		const user = userEvent.setup();
		const next = async () => {
			await user.click(screen.getByRole('button', { name: m.pagination_next() }));
			await waitFor(() => expect(logReads(api, page).at(-1)).toMatch(/\boffset=25&limit=25$/));
		};
		await next();
		await user.click(view(page.view.label()));
		await waitFor(() =>
			expect(logReads(api, page).at(-1)).toMatch(`?${page.view.query}&offset=0&limit=25`)
		);
		await next();
		await choose(
			user,
			screen.getByRole('combobox', { name: page.filter.label() }),
			page.filter.value
		);
		await waitFor(() =>
			expect(logReads(api, page).at(-1)).toMatch(
				`?${page.view.query}&${page.filter.query}&offset=0&limit=25`
			)
		);
		expect(calls(api)).toContain(`GET ${page.api}/c1/${page.items}/summary?${page.filter.query}`);
		move(page, OTHER);
		await heading(OTHER.name);
		await waitFor(() =>
			expect(readsOf(api, `${page.api}/c2/${page.items}`)).toEqual([
				`GET ${page.api}/c2/${page.items}?offset=0&limit=25`,
				`GET ${page.api}/c2/${page.items}/summary`
			])
		);
	});

	it('tells a log that is empty from one in which nothing fits the choice', async () => {
		const said = {
			mails: [m.mailbox_mails_none(), m.mailbox_mails_none_chosen()],
			files: [m.folder_files_none(), m.folder_files_none_chosen()],
			deliveries: [m.delivery_none(), m.delivery_none_chosen()]
		} as Record<string, string[]>;
		const [none, noneChosen] = said[page.items];
		serve(page, {
			[`GET ${page.api}/c1/${page.items}`]: () => ({ items: [], total: 0, next_offset: null })
		});
		render(Page);
		expect(await screen.findByText(none)).toBeTruthy();
		await choose(
			userEvent.setup(),
			screen.getByRole('combobox', { name: page.filter.label() }),
			page.filter.value
		);
		expect(await screen.findByText(noneChosen)).toBeTruthy();
		expect(screen.queryByText(none)).toBeNull();
	});

	it('reads the channel and its log again after a break of the stream', async () => {
		const api = serve(page);
		render(Page);
		await screen.findByRole('table');
		await settled();
		expect(channelReads(api, page)).toHaveLength(1);
		expect(logReads(api, page)).toHaveLength(1);
		events.generation += 1;
		await waitFor(() => expect(logReads(api, page)).toHaveLength(2));
		expect(channelReads(api, page)).toHaveLength(2);
	});

	it('stays as it is, the problem above, when a break of the stream leaves the server away', async () => {
		let down = false;
		const api = serve(page, {
			[`GET ${page.api}/c1`]: () => (down ? problem(500) : page.channel('c1', FIRST.name)),
			[`GET ${page.api}/c1/${page.items}`]: () => ({
				items: [page.item],
				total: 60,
				next_offset: 25
			})
		});
		render(Page);
		const table = await screen.findByRole('table');
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.pagination_next() }));
		await waitFor(() => expect(logReads(api, page).at(-1)).toMatch(/\?offset=25&limit=25$/));
		down = true;
		events.generation += 1;
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(table.isConnected).toBe(true);
		down = false;
		// Tried again, its log stands where it stood.
		await user.click(screen.getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
		await settled();
		expect(table.isConnected).toBe(true);
		expect(logReads(api, page).at(-1)).toMatch(/\?offset=25&limit=25$/);
	});

	it('shows the newest answer for the channel, not the slowest', async () => {
		const reads = held();
		serve(page, { [`GET ${page.api}/c1`]: reads.route });
		render(Page);
		await waitFor(() => expect(reads.asked).toBe(1));
		reads.answer(page.channel('c1', FIRST.name));
		await screen.findByRole('table');
		events.generation += 1;
		await waitFor(() => expect(reads.asked).toBe(2));
		events.generation += 1;
		await waitFor(() => expect(reads.asked).toBe(3));
		reads.answer(page.channel('c1', 'Zuhause'), 2);
		await heading('Zuhause');
		reads.answer(page.channel('c1', FIRST.name), 1);
		await settled();
		expect(await heading('Zuhause')).toBeTruthy();
	});

	it('keeps nothing of a channel that is gone or out of reach', async () => {
		const next = held();
		let gone = false;
		serve(page, {
			[`GET ${page.api}/c1`]: () => (gone ? problem(404) : page.channel('c1', FIRST.name)),
			[`GET ${page.api}/c2`]: next.route
		});
		render(Page);
		await screen.findByRole('table');
		gone = true;
		events.generation += 1;
		expect(await screen.findByText(page.notFoundText())).toBeTruthy();
		expect(screen.queryByRole('table')).toBeNull();
		expect(screen.queryByText(FIRST.name)).toBeNull();
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		// The next channel starts without the problem of this one.
		move(page, OTHER);
		await waitFor(() => expect(next.asked).toBe(1));
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('loads once when it opens after the stream broke before', async () => {
		events.generation = 2; // two reconnects on earlier pages
		const api = serve(page);
		render(Page);
		await screen.findByRole('table');
		await settled();
		expect(channelReads(api, page)).toHaveLength(1);
		expect(logReads(api, page)).toHaveLength(1);
	});

	it('takes the question about deleting the one before with it', async () => {
		serve(page, channelApi(page, OTHER));
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: page.deleteTitle(FIRST.name) })
		);
		await screen.findByRole('alertdialog', { name: page.deleteTitle(FIRST.name) });
		move(page, OTHER);
		await screen.findByText(OTHER.name);
		await left('alertdialog');
	});

	it('says that the channel is deleted from its head, and goes back to the list', async () => {
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const api = serve(page, { [`DELETE ${page.api}/c1`]: () => noContent() });
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: page.deleteTitle(FIRST.name) }));
		const ask = await screen.findByRole('alertdialog');
		expect(calls(api)).not.toContain(`DELETE ${page.api}/c1`);
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith(page.back));
		expect(calls(api)).toContain(`DELETE ${page.api}/c1`);
		expect(said).toHaveBeenCalledExactlyOnceWith(page.deleted());
	});

	it.each(WAYS_ON)(
		'takes nobody back who %s while it was deleted from its head, and says that it is',
		async (_, goOn) => {
			const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
			const late = held();
			const api = serve(page, {
				...channelApi(page, OTHER),
				[`DELETE ${page.api}/c1`]: late.route
			});
			const { unmount } = render(Page);
			const user = userEvent.setup();
			await user.click(await screen.findByRole('button', { name: page.deleteTitle(FIRST.name) }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await waitFor(() => expect(late.asked).toBe(1));
			goOn(page, unmount);
			late.answer(noContent());
			await settled(api);
			expect(said).toHaveBeenCalledExactlyOnceWith(page.deleted());
			expect(goto).not.toHaveBeenCalled();
		}
	);
});

describe.each(INTAKE)('the page of $name, which runs', (page) => {
	let Page: Component;

	beforeEach(async () => {
		Page = (await page.page()).default;
		move(page);
	});

	const tip = () => screen.queryByRole('button', { name: m.hint_about({ name: page.logTitle() }) });

	it('names in the log’s tip as many kept items as the API', async () => {
		serve(page);
		render(Page);
		const button = await screen.findByRole('button', {
			name: m.hint_about({ name: page.logTitle() })
		});
		await userEvent.setup().click(button);
		expect(await screen.findByText(page.tipText(formatNumber(300)))).toBeTruthy();
	});

	it('has no tip while the summary is not there', async () => {
		serve(page, { [`GET ${page.api}/c1/${page.items}/summary`]: noAnswer });
		render(Page);
		expect(await screen.findByText(page.logTitle())).toBeTruthy();
		expect(tip()).toBeNull();
	});

	it('shows no waiting items of the channel before, whose log answers late', async () => {
		const { promise, resolve } = Promise.withResolvers<unknown>();
		const api = serve(page, {
			[`GET ${page.api}/c1/${page.items}/summary`]: () => promise,
			[`GET ${page.api}/c2`]: () => problem(404)
		});
		render(Page);
		await waitFor(() => expect(logReads(api, page)).toHaveLength(1));
		move(page, OTHER);
		await screen.findByText(page.notFoundText());
		resolve({ ...page.summary, waiting: [page.waiting] });
		await settled();
		expect(screen.queryByText(page.waitingText())).toBeNull();
		expect(screen.getAllByRole('alert')).toHaveLength(1);
	});

	it('says nothing more of what waits once the channel is gone', async () => {
		let gone = false;
		serve(page, {
			[`GET ${page.api}/c1`]: () => (gone ? problem(404) : page.channel('c1', FIRST.name)),
			[`GET ${page.api}/c1/${page.items}/summary`]: () => ({
				...page.summary,
				waiting: [page.waiting]
			})
		});
		render(Page);
		expect(await screen.findByText(page.waitingText())).toBeTruthy();
		gone = true;
		events.generation += 1;
		expect(await screen.findByText(page.notFoundText())).toBeTruthy();
		expect(screen.queryByText(page.waitingText())).toBeNull();
	});

	it('reads the channel and its log again when a run of it ends, not when one of another does', async () => {
		const send = streamEvents();
		const api = serve(page);
		render(Page);
		await screen.findByRole('table');
		expect(logReads(api, page)).toHaveLength(1);
		send(...page.ended(OTHER.id));
		await settled();
		expect(logReads(api, page)).toHaveLength(1);
		send(...page.ended(FIRST.id));
		await waitFor(() => expect(logReads(api, page)).toHaveLength(2));
		expect(channelReads(api, page)).toHaveLength(2);
	});

	it('says in its head what needs a look', async () => {
		serve(page, {
			[`GET ${page.api}/c1`]: () => ({
				...page.channel('c1', FIRST.name),
				fallback_reason: page.fallback
			})
		});
		render(Page);
		expect(await screen.findByText(reasonText(page.fallback))).toBeTruthy();
	});

	it('starts a run on demand, one at a time', async () => {
		const run = `POST ${page.api}/c1/${page.run}`;
		const { promise, resolve } = Promise.withResolvers<null>();
		const api = serve(page, { [run]: () => promise });
		render(Page);
		await screen.findByRole('table');
		const user = userEvent.setup();
		const start = screen.getAllByRole('button', { name: page.runLabel() })[0];
		await user.click(start);
		await waitFor(() => expect(calls(api)).toContain(run));
		expect(isOff(start)).toBe(true);
		await user.click(start);
		expect(calls(api).filter((call) => call === run)).toHaveLength(1);
		resolve(null);
		await waitFor(() => expect(isOff(start)).toBe(false));
	});

	it('says that a run on demand waits, and why none could be started', async () => {
		const [waits, failed] = [vi.spyOn(toast, 'success'), vi.spyOn(toast, 'error')];
		let down = false;
		serve(page, {
			[`POST ${page.api}/c1/${page.run}`]: () => (down ? problem(500, { detail: 'boom' }) : null)
		});
		render(Page);
		await screen.findByRole('table');
		const user = userEvent.setup();
		const start = screen.getAllByRole('button', { name: page.runLabel() })[0];
		await user.click(start);
		await waitFor(() => expect(waits).toHaveBeenCalledExactlyOnceWith(page.runQueued()));
		expect(failed).not.toHaveBeenCalled();
		down = true;
		await user.click(start);
		await waitFor(() => expect(failed).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(waits).toHaveBeenCalledOnce();
	});

	it('closes its dialog and shows what it saved at once, before the channel is read anew', async () => {
		const api = serve(page, {
			...page.dialog,
			[`PATCH ${page.api}/c1`]: () => page.channel('c1', 'Zuhause')
		});
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.edit_do() }));
		const save = await screen.findByRole('button', { name: m.save() });
		holdReads(api);
		await user.click(save);
		await left('dialog');
		expect(await heading('Zuhause')).toBeTruthy();
	});

	it('reads the log anew once its dialog saved the channel', async () => {
		const api = serve(page, {
			...page.dialog,
			[`PATCH ${page.api}/c1`]: () => page.channel('c1', FIRST.name)
		});
		render(Page);
		await screen.findByRole('table');
		expect(logReads(api, page)).toHaveLength(1);
		const user = userEvent.setup();
		await user.click(screen.getByRole('button', { name: m.edit_do() }));
		await user.click(await screen.findByRole('button', { name: m.save() }));
		await waitFor(() => expect(logReads(api, page)).toHaveLength(2));
	});

	it('drops what its dialog saved once another channel is shown', async () => {
		const saved = Promise.withResolvers<object>();
		const api = serve(page, {
			...page.dialog,
			...channelApi(page, OTHER),
			[`PATCH ${page.api}/c1`]: () => saved.promise
		});
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.edit_do() }));
		await user.click(await screen.findByRole('button', { name: m.save() }));
		await waitFor(() => expect(calls(api)).toContain(`PATCH ${page.api}/c1`));
		move(page, OTHER);
		await waitFor(() => expect(document.querySelector('h1')?.textContent).toContain(OTHER.name));
		holdReads(api);
		saved.resolve(page.channel('c1', FIRST.name));
		await left('dialog');
		expect(document.querySelector('h1')?.textContent).toContain(OTHER.name);
	});

	it('goes back to the intake channels after deleting the channel in its dialog, as from its head', async () => {
		let gone = false;
		serve(page, {
			[`GET ${page.api}/c1`]: () => (gone ? problem(404) : page.channel('c1', FIRST.name)),
			...page.dialog,
			[`DELETE ${page.api}/c1`]: () => {
				gone = true;
				return noContent();
			}
		});
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.edit_do() }));
		const dialog = await screen.findByRole('dialog');
		await user.click(within(dialog).getByRole('button', { name: page.deleteTitle(FIRST.name) }));
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith(page.back));
		// Not on the page of a channel that is gone.
		expect(screen.queryByText(page.notFoundText())).toBeNull();
	});

	it.each(WAYS_ON)(
		'takes nobody back who %s while its dialog deleted it, and says that it is',
		async (_, goOn) => {
			const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
			const late = held();
			const api = serve(page, {
				...channelApi(page, OTHER),
				...page.dialog,
				[`DELETE ${page.api}/c1`]: late.route
			});
			const { unmount } = render(Page);
			const user = userEvent.setup();
			await user.click(await screen.findByRole('button', { name: m.edit_do() }));
			const dialog = await screen.findByRole('dialog');
			await user.click(within(dialog).getByRole('button', { name: page.deleteTitle(FIRST.name) }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await waitFor(() => expect(late.asked).toBe(1));
			goOn(page, unmount);
			late.answer(noContent());
			await settled(api);
			expect(said).toHaveBeenCalledExactlyOnceWith(page.deleted());
			expect(goto).not.toHaveBeenCalled();
		}
	);
});
