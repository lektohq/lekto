// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { goto } from '$app/navigation';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { MAX_CHOSEN, MAX_DOCUMENTS } from '#lib/bulk.ts';
import { POLL } from '#lib/bulk.svelte.ts';
import { events } from '#lib/events.svelte.ts';
import { formatNumber } from '#lib/i18n.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { returnTo } from '#lib/return-to.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session, type User } from '#lib/session.svelte.ts';
import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
import BulkSkipped from '#lib/components/BulkSkipped.svelte';
import {
	acceptedOf,
	inboxItem,
	openCheck,
	openNode,
	operationOf,
	OWNER,
	summaryOf
} from '#lib/testing/documents.ts';
import { memberOf, spaceOf, userOf } from '#lib/testing/master-data.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { leave } from '#lib/testing/leaving.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import {
	calls,
	fakeApi,
	held,
	holdReads,
	inTurn,
	masterData,
	noContent,
	problem,
	type Routes
} from '#lib/testing/api.ts';
import { graphOf, pipelineOf } from '#lib/testing/pipeline.ts';
import { choose as chooseIn } from '#lib/testing/select.ts';
import { uploads } from '#lib/upload.svelte.ts';
import { keepShare } from '#lib/shared-files.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { load } from './[id]/+page.ts';
import Page from './+page.svelte';
import { fakeBack, fakeGoto, goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left, takeFromMenu } from '#lib/testing/layers.ts';
import { settled } from '#lib/testing/time.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const USERS = [
	userOf({ id: OWNER, username: 'john' }),
	userOf({ id: 'admin-1', username: 'admin' })
];
const SPACES = [
	spaceOf({ id: 'space-1', personal_of: OWNER, members: [memberOf(OWNER)] }),
	spaceOf({ id: 'space-2', personal_of: 'admin-1', members: [memberOf('admin-1')] }),
	spaceOf({
		id: 'space-house',
		name: 'Haushalt',
		members: [
			memberOf(OWNER, { username: 'john' }),
			memberOf('erika-1', { username: 'erika', role: 'read' })
		]
	})
];

type Items = ReturnType<typeof inboxItem>[];

function start(items: Items | ((tab: string | null) => Items), summary = summaryOf({ new: 1 })) {
	const api = fakeApi({
		...masterData(),
		'GET /api/v1/inbox': (_, url) => ({
			items: typeof items === 'function' ? items(url.searchParams.get('tab')) : items,
			next_cursor: null
		}),
		'GET /api/v1/inbox/summary': () => summary,
		'GET /api/v1/users': () => USERS,
		'POST /api/v1/inbox/seen': () => ({ marked: 2 }),
		'PUT /api/v1/documents/n1/seen': () => noContent(),
		'DELETE /api/v1/documents/s1/seen': () => noContent(),
		'POST /api/v1/documents': () => acceptedOf('doc-new'),
		'GET /api/v1/spaces': () => SPACES
	});
	vi.stubGlobal('fetch', api);
	inbox.summary = summary;
	render(Page);
	return api;
}

function signedIn(role: User['role'] = 'user') {
	signIn(role, role === 'admin' ? { id: 'admin-1', username: 'admin' } : { id: OWNER });
}

beforeEach(() => {
	goTo('/ui/inbox');
	phone.override(false);
	signedIn();
});

afterEach(() => {
	inbox.summary = null;
	uploads.reset();
	phone.override(null);
	session.clear();
});

function tabs() {
	return within(screen.getByRole('navigation', { name: m.inbox_tabs_label() }));
}

describe('the inbox comes back to the place it was left at', () => {
	it('gives the way back of a document this place', async () => {
		start(['Eins', 'Zwei'].map((title) => inboxItem('new', { id: title, title })));
		await screen.findByText('Zwei');
		vi.stubGlobal('scrollY', 900);
		leave(new URL('http://lekto/ui/documents/Zwei'));
		expect(returnTo.inboxState).toEqual({ place: { y: 900, loaded: 2 } });
	});

	it('loads as many documents as it showed, then goes to the place', async () => {
		const pages: Record<string, { items: Items; next_cursor: string | null }> = {
			'': { items: [inboxItem('new', { id: 'd1', title: 'Eins' })], next_cursor: 'c1' },
			c1: { items: [inboxItem('new', { id: 'd2', title: 'Zwei' })], next_cursor: 'c2' },
			c2: { items: [inboxItem('new', { id: 'd3', title: 'Drei' })], next_cursor: 'c3' }
		};
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) => pages[url.searchParams.get('cursor') ?? ''],
			'GET /api/v1/inbox/summary': () => summaryOf({ new: 1 }),
			'GET /api/v1/users': () => USERS,
			'GET /api/v1/spaces': () => SPACES
		});
		vi.stubGlobal('fetch', api);
		const scrolled: { y: number; rows: number }[] = [];
		vi.stubGlobal('scrollTo', (_x: number, y: number) =>
			scrolled.push({ y, rows: screen.queryAllByText(/^(Eins|Zwei|Drei)$/).length })
		);
		vi.stubGlobal('scrollY', 900);
		const { component } = render(Page);
		const { snapshot } = component as unknown as {
			snapshot: { capture: () => unknown; restore: (kept: unknown) => void };
		};
		await screen.findByText('Eins');
		expect(snapshot.capture()).toEqual({ y: 900, loaded: 1 });
		expect(scrolled).toEqual([]);

		snapshot.restore({ y: 900, loaded: 3 });
		await waitFor(() => expect(scrolled).toEqual([{ y: 900, rows: 3 }]));
		// Three were shown: no fourth page is asked for.
		expect(calls(api).filter((call) => call.startsWith('GET /api/v1/inbox?'))).toHaveLength(2);
	});
});

describe('the inbox after a reconnect of the event stream', () => {
	it('reads anew every page it shows, in its place', async () => {
		streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		let all = ['Eins', 'Zwei', 'Drei'];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				// Two to a page; the cursor is where the next one starts.
				'GET /api/v1/inbox': (_, url) => {
					const from = Number(url.searchParams.get('cursor') ?? 0);
					return {
						items: all
							.slice(from, from + 2)
							.map((title) => inboxItem('review', { id: title, title })),
						next_cursor: from + 2 < all.length ? String(from + 2) : null
					};
				},
				'GET /api/v1/users': () => USERS,
				'GET /api/v1/spaces': () => SPACES
			})
		);
		render(Page);
		const row = (await screen.findByText('Eins')).closest('li')!;
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		await screen.findByText('Drei');
		all = ['Neu', ...all];
		FakeEventSource.last.onopen?.();
		await screen.findByText('Neu');
		expect(screen.getByText('Drei')).toBeTruthy();
		// The rows stay where they are: the list was never empty.
		expect(row.isConnected).toBe(true);
	});
});

describe('back from a document, the inbox stands on it', () => {
	const items = (ids: string[]) => ids.map((id) => inboxItem('new', { id, title: `Brief ${id}` }));
	const focused = () =>
		document.activeElement?.closest<HTMLElement>('[data-list-item]')?.dataset.listItem;

	beforeEach(() => {
		vi.stubGlobal('scrollTo', () => {});
		goTo('/ui/inbox', {}, { place: { y: 0, loaded: 3 }, by: OWNER });
	});

	it('with the focus on the document one comes back from, J going on from it', async () => {
		returnTo.rememberDocument('d2', ['d1', 'd2', 'd3']);
		start(items(['d1', 'd2', 'd3']));
		await waitFor(() => expect(focused()).toBe('d2'));
		await userEvent.keyboard('j');
		expect(focused()).toBe('d3');
	});

	it('on the one after it where it left the inbox', async () => {
		returnTo.rememberDocument('d2', ['d1', 'd2', 'd3']);
		start(items(['d1', 'd3']));
		await waitFor(() => expect(focused()).toBe('d3'));
	});
});

describe('inbox tabs', () => {
	it('lists everything open without a tab, and links each tab', async () => {
		const api = start([inboxItem('review')], summaryOf({ review: 1, new: 2, done: 4 }));
		await screen.findByText(m.lane_yellow());
		expect(calls(api)).toContain('GET /api/v1/inbox');
		const links = tabs().getAllByRole('link');
		expect(links.map((link) => link.getAttribute('href'))).toEqual([
			'/ui/inbox',
			'/ui/inbox?tab=new',
			'/ui/inbox?tab=review',
			'/ui/inbox?tab=intervene',
			'/ui/inbox?tab=processing',
			'/ui/inbox?tab=done'
		]);
		expect(links.map((link) => link.getAttribute('aria-keyshortcuts'))).toEqual([
			'1',
			'2',
			'3',
			'4',
			'5',
			'6'
		]);
		expect(links[0].getAttribute('aria-current')).toBe('page');
		// Each with its count in the summary; an empty tab has none.
		expect(links.map((link) => link.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
			`${m.inbox_all()} 3`,
			`${m.inbox_new()} 2`,
			`${m.inbox_review()} 1`,
			m.inbox_intervene(),
			m.inbox_processing(),
			`${m.inbox_done()} 4`
		]);
	});

	it('shows the tab of the URL', async () => {
		goTo('/ui/inbox?tab=intervene');
		const api = start([inboxItem('intervene')], summaryOf({ intervene: 1 }));
		await screen.findByText(m.lane_red());
		expect(calls(api)).toContain('GET /api/v1/inbox?tab=intervene');
		const current = tabs().getByRole('link', { current: 'page' });
		expect(current.getAttribute('href')).toBe('/ui/inbox?tab=intervene');
	});

	it('takes an unknown tab for everything open', async () => {
		goTo('/ui/inbox?tab=bogus');
		const api = start([]);
		await screen.findByText(m.inbox_empty());
		expect(calls(api)).toContain('GET /api/v1/inbox');
		expect(calls(api).some((call) => call.includes('tab='))).toBe(false);
	});

	it.each([
		['', m.inbox_empty],
		['?tab=new', m.inbox_empty_new],
		['?tab=review', m.inbox_empty_review],
		['?tab=intervene', m.inbox_empty_intervene],
		['?tab=processing', m.inbox_empty_processing],
		['?tab=done', m.inbox_empty_done]
	])('says per tab that it is empty: "%s"', async (tab, text) => {
		goTo(`/ui/inbox${tab}`);
		start([]);
		// The owl only where nothing at all waits, which is a moment of its own.
		const note = (await screen.findByText(text())).closest('div')!;
		expect(note.querySelector('svg') !== null).toBe(tab === '');
	});

	it('goes to the tabs with 1 to 6', async () => {
		start([inboxItem('review')], summaryOf({ review: 1 }));
		await screen.findByText(m.lane_yellow());
		vi.mocked(goto).mockClear();
		await userEvent.keyboard('162345');
		expect(vi.mocked(goto).mock.calls.map(([href]) => href)).toEqual([
			'/ui/inbox',
			'/ui/inbox?tab=done',
			'/ui/inbox?tab=new',
			'/ui/inbox?tab=review',
			'/ui/inbox?tab=intervene',
			'/ui/inbox?tab=processing'
		]);
	});
});

describe('inbox rows', () => {
	it('stands in groups by what is to be done, a document under each of its questions', async () => {
		const asking = {
			open: [
				openNode('judge', 'contact; document type', [
					openCheck('contact', 'nur ein Signal nennt „Muster Bank“'),
					openCheck('document_type', 'die Signale sind uneins')
				])
			]
		};
		start(
			[
				inboxItem('review', { id: 'y1', title: 'Zwei Fragen' }, { ...asking, group: 'contact' }),
				inboxItem(
					'review',
					{ id: 'y1', title: 'Zwei Fragen' },
					{ ...asking, group: 'document_type' }
				),
				inboxItem('new', { id: 'n1', title: 'Neu da' })
			],
			// Of the contact's documents this page has the first.
			summaryOf({ review: 41, new: 1, groups: { contact: 41, document_type: 1, new: 1 } })
		);
		const contact = await screen.findByRole('region', { name: m.inbox_group_contact() });
		const type = screen.getByRole('region', { name: m.inbox_group_document_type() });
		expect(within(contact).getByRole('heading').textContent).toContain('41');
		// Each says what it asks without the field its title names; the lane only once, beside it.
		expect(within(contact).getAllByText('Nur ein Signal nennt „Muster Bank“')).toHaveLength(2);
		expect(within(type).getAllByText('Die Signale sind uneins')).toHaveLength(2);
		expect(within(contact).getAllByText(m.lane_yellow())).toHaveLength(1);
		expect(screen.getByRole('region', { name: m.inbox_new() })).toBeTruthy();
		// The Beam goes through the document once.
		const link = within(contact).getByRole('link');
		link.focus();
		await userEvent.keyboard('{Enter}');
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			state: { beam: { ids: ['y1', 'n1'], index: 0 } }
		});
	});

	it('names no group in a tab of one, and keeps the lane in the row there', async () => {
		goTo('/ui/inbox?tab=intervene');
		start([
			inboxItem(
				'intervene',
				{ id: 'r1', title: 'Rot' },
				{ open: [openNode('ocr', 'OCR gescheitert', [], { outcome: 'failed' })] }
			)
		]);
		const row = (await screen.findByText('Rot')).closest('li')!;
		expect(screen.queryByRole('region', { name: m.inbox_intervene() })).toBeNull();
		expect(within(row).getAllByText(m.lane_red())).toHaveLength(2);
	});

	it('shows the progress of a document in processing and why one waits', async () => {
		start([
			inboxItem('processing', { id: 'p1', title: 'Läuft noch' }),
			inboxItem(
				'review',
				{ id: 'y1', title: 'Gelb' },
				{
					open: [openNode('judge', 'Kontakt unsicher')]
				}
			)
		]);
		const running = (await screen.findByText('Läuft noch')).closest('li')!;
		expect(within(running).getByRole('progressbar')).toBeTruthy();
		const yellow = screen.getByText('Gelb').closest('li')!;
		expect(within(yellow).getByText(m.lane_yellow())).toBeTruthy();
		// Once under the tags for a phone, once at the end of the row for a desktop.
		expect(within(yellow).getAllByText('Kontakt unsicher')).toHaveLength(2);
		// No action of its own: its link shows it in the Beam.
		expect(within(yellow).queryAllByRole('button')).toEqual([]);
		expect(within(yellow).getByRole('link').getAttribute('aria-haspopup')).toBe('dialog');
		expect(within(running).getByRole('link').getAttribute('href')).toBe(
			'/ui/documents/p1?from=inbox'
		);
	});

	it('shows a pointer the reason in full where its two lines do not hold it', async () => {
		const reason = 'Kontakt unsicher: die Signale nennen zwei, und kein Sprachmodell entscheidet';
		start([
			inboxItem('review', { id: 'y1', title: 'Gelb' }, { open: [openNode('judge', reason)] })
		]);
		const row = (await screen.findByText('Gelb')).closest('li')!;
		const shown = within(row)
			.getAllByText(reason)
			.find((element) => !element.closest('a'))!;
		Object.defineProperty(shown, 'scrollHeight', { value: 60 });
		Object.defineProperty(shown, 'clientHeight', { value: 40 });
		expect(await tooltipOf(userEvent.setup(), shown)).toBe(reason);
	});

	it('shows a row in the Beam with the fields that keep it here', async () => {
		start([inboxItem('review', { id: 'y1', title: 'Gelb', lane: 'yellow' })]);
		const row = (await screen.findByText('Gelb')).closest('li')!;
		const link = within(row).getByRole('link');
		link.focus();
		await userEvent.keyboard('{Enter}');
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			shallow: true,
			state: { beam: { ids: ['y1'], index: 0, origin: 'inbox', source: { kind: 'review' } } }
		});
	});

	it('names the space Lekto suggests, and who would see the document there', async () => {
		start([
			inboxItem(
				'review',
				{ id: 'y2', title: 'Vorschlag' },
				{
					open: [
						openNode('judge', 'space: suggests another space, which shows it to more people', [
							openCheck('space', 'suggests another space, which shows it to more people', {
								suggestion: 'space-house'
							})
						])
					]
				}
			)
		]);
		const row = (await screen.findByText('Vorschlag')).closest('li')!;
		expect(
			await within(row).findAllByText(m.space_suggestion_for({ space: 'Haushalt', names: 'erika' }))
		).toHaveLength(2);
	});

	it('marks a new document calmly, with "seen" in its row', async () => {
		const api = start([inboxItem('new', { id: 'n1', title: 'Neu da' })]);
		const row = (await screen.findByText('Neu da')).closest('li')!;
		expect(within(row).getByText(m.inbox_new())).toBeTruthy();
		expect(row.querySelector('[data-lane]')).toBeNull();
		await userEvent.click(within(row).getByRole('button', { name: m.inbox_seen() }));
		await waitFor(() => expect(calls(api)).toContain('PUT /api/v1/documents/n1/seen'));
		// Afterwards the list and the counts are fetched again.
		await waitFor(() =>
			expect(calls(api).filter((call) => call === 'GET /api/v1/inbox/summary')).toHaveLength(1)
		);
		expect(calls(api).filter((call) => call === 'GET /api/v1/inbox').length).toBeGreaterThan(1);
	});

	it('marks the new document J went to seen with M', async () => {
		const api = start([inboxItem('new', { id: 'n1', title: 'Neu da' })]);
		await screen.findByText('Neu da');
		await userEvent.keyboard('j');
		await userEvent.keyboard('m');
		await waitFor(() => expect(calls(api)).toContain('PUT /api/v1/documents/n1/seen'));
	});

	it('leaves a document that is not new alone with M', async () => {
		const api = start([inboxItem('review', { id: 'n1', title: 'Zu prüfen' })]);
		await screen.findByText('Zu prüfen');
		await userEvent.keyboard('j');
		await userEvent.keyboard('m');
		await settled(api);
		expect(calls(api).filter((call) => call.includes('/seen'))).toEqual([]);
	});

	it('holds "seen" of each document until its own answer', async () => {
		const answers = { n1: held(), n2: held() };
		const items = ['n1', 'n2'].map((id) => inboxItem('new', { id, title: `Neu ${id}` }));
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': () => ({ items, next_cursor: null }),
			'GET /api/v1/inbox/summary': () => summaryOf({ new: 2 }),
			'PUT /api/v1/documents/n1/seen': answers.n1.route,
			'PUT /api/v1/documents/n2/seen': answers.n2.route
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Neu n2');
		const seen = (at: number) => screen.getAllByRole('button', { name: m.inbox_seen() })[at];
		await userEvent.click(seen(0));
		await userEvent.click(seen(1));
		await waitFor(() => expect(answers.n2.asked).toBe(1));
		expect([isOff(seen(0)), isOff(seen(1))]).toEqual([true, true]);
		answers.n1.answer(noContent());
		await waitFor(() => expect(isOff(seen(0))).toBe(false));
		expect(isOff(seen(1))).toBe(true);
	});

	it('goes on from the next document after M, and keeps the list it had loaded', async () => {
		let left = ['n1', 'n2', 'n3', 'n4'];
		const page = (from: number, next: string | null) => ({
			items: left.slice(from, from + 2).map((id) => inboxItem('new', { id, title: `Neu ${id}` })),
			next_cursor: next
		});
		const again = held();
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) => {
				if (left.length < 4) return again.route();
				return url.searchParams.get('cursor') ? page(2, null) : page(0, 'more');
			},
			'GET /api/v1/inbox/summary': () => summaryOf({ new: left.length }),
			'PUT /api/v1/documents/n2/seen': () => {
				left = left.filter((id) => id !== 'n2');
				return noContent();
			}
		});
		vi.stubGlobal('fetch', api);
		inbox.summary = summaryOf({ new: 4 });
		render(Page);
		await screen.findByText('Neu n1');
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		await screen.findByText('Neu n4');
		const at = () =>
			document.activeElement?.closest('[data-list-item]')?.getAttribute('data-list-item');
		await userEvent.keyboard('jj');
		expect(at()).toBe('n2');
		await userEvent.keyboard('m');
		// While the list is read again it stands as it was.
		await waitFor(() => expect(again.asked).toBe(1));
		expect(screen.getAllByText(/^Neu n\d$/)).toHaveLength(4);
		again.answer(page(0, 'more'));
		await waitFor(() => expect(again.asked).toBe(2));
		again.answer(page(2, null), 1);
		await waitFor(() => expect(screen.queryByText('Neu n2')).toBeNull());
		expect(screen.getAllByText(/^Neu n\d$/)).toHaveLength(3);
		await settled();
		expect(at()).toBe('n3');
		await userEvent.keyboard('j');
		expect(at()).toBe('n4');
	});

	it('asks before it marks everything new as seen', async () => {
		const user = userEvent.setup();
		const api = start([inboxItem('new'), inboxItem('new', { id: 'doc-2' })], summaryOf({ new: 2 }));
		await screen.findAllByText(m.inbox_new());
		await user.click(screen.getByRole('button', { name: m.inbox_all_seen() }));
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.inbox_all_seen_text({ count: 2 }));
		expect(dialog.textContent).not.toContain(m.inbox_all_seen_text_one());
		await user.click(within(dialog).getByRole('button', { name: m.cancel() }));
		expect(calls(api).some((call) => call.startsWith('POST'))).toBe(false);
		// bits-ui gives the page its pointer back once the dialog is gone.
		await waitFor(() => expect(document.body.style.pointerEvents).not.toBe('none'));

		await user.click(screen.getByRole('button', { name: m.inbox_all_seen() }));
		const again = await screen.findByRole('alertdialog');
		// The question closes once they are marked, before the list loads.
		holdReads(api);
		await user.click(within(again).getByRole('button', { name: m.inbox_all_seen_confirm() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/inbox/seen'));
		await left('alertdialog');
		await waitFor(() => expect(document.body.style.pointerEvents).not.toBe('none'));
	});

	it('speaks of the one new document as one', async () => {
		start([inboxItem('new')], summaryOf({ new: 1 }));
		await userEvent.click(await screen.findByRole('button', { name: m.inbox_all_seen() }));
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.inbox_all_seen_text_one());
	});

	it('lists and marks what all users have while an admin includes them, and only then', async () => {
		signedIn('admin');
		const api = start([inboxItem('new')]);
		await followsReach(api);
		scope.set(true);
		await userEvent.click(screen.getByRole('button', { name: m.inbox_all_seen() }));
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.inbox_all_seen_confirm() }));
		await left('alertdialog');
		expect(calls(api)).toContain('POST /api/v1/inbox/seen?all_users=true');
	});

	it('offers "mark all as seen" only while something is new', async () => {
		start([inboxItem('review')], summaryOf({ review: 1 }));
		await screen.findByText(m.lane_yellow());
		expect(screen.queryByRole('button', { name: m.inbox_all_seen() })).toBeNull();
	});

	it('offers it in no tab that shows none of the new ones', async () => {
		goTo('/ui/inbox?tab=review');
		start([inboxItem('review')], summaryOf({ review: 1, new: 2 }));
		await screen.findByText(m.lane_yellow());
		expect(screen.queryByRole('button', { name: m.inbox_all_seen() })).toBeNull();
	});

	it('tells how, when and by whom a document left, and offers a seen one as new again', async () => {
		goTo('/ui/inbox?tab=done');
		const api = start(
			[
				inboxItem('done', { id: 's1', title: 'Gesehen' }),
				inboxItem(
					'done',
					{ id: 'c1', title: 'Bestätigt' },
					{
						done: {
							how: 'confirmed',
							at: '2026-10-18T10:00:00Z',
							by: 'admin-1',
							via_token: null
						}
					}
				)
			],
			summaryOf({ done: 2 })
		);
		const seen = (await screen.findByText('Gesehen')).closest('li')!;
		const confirmed = screen.getByText('Bestätigt').closest('li')!;
		await waitFor(() =>
			expect(
				within(confirmed).getByText(
					new RegExp(`^${m.inbox_done_confirmed({ who: 'admin', when: '.+' })}$`)
				)
			).toBeTruthy()
		);
		expect(
			within(seen).getByText(
				new RegExp(`^${m.inbox_done_seen({ who: m.inbox_by_you(), when: '.+' })}$`)
			)
		).toBeTruthy();
		expect(within(confirmed).queryAllByRole('button')).toEqual([]);
		await userEvent.click(within(seen).getByRole('button', { name: m.inbox_unseen() }));
		await waitFor(() => expect(calls(api)).toContain('DELETE /api/v1/documents/s1/seen'));
	});

	it('starts done over after "mark as new", not on with the old cursor', async () => {
		goTo('/ui/inbox?tab=done');
		let renewed = false;
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) => {
				const cursor = url.searchParams.get('cursor');
				if (renewed)
					return { items: [inboxItem('done', { id: 'c1', title: 'Zwei' })], next_cursor: null };
				return cursor
					? { items: [inboxItem('done', { id: 'c1', title: 'Zwei' })], next_cursor: null }
					: { items: [inboxItem('done', { id: 's1', title: 'Eins' })], next_cursor: 's1' };
			},
			'GET /api/v1/inbox/summary': () => summaryOf({ done: 2 }),
			'DELETE /api/v1/documents/s1/seen': () => {
				renewed = true;
				return noContent();
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const row = (await screen.findByText('Eins')).closest('li')!;
		await userEvent.click(within(row).getByRole('button', { name: m.inbox_unseen() }));
		await screen.findByText('Zwei');
		const after = calls(api).slice(calls(api).indexOf('DELETE /api/v1/documents/s1/seen'));
		expect(after).toContain('GET /api/v1/inbox?tab=done');
		expect(after.some((call) => call.includes('cursor='))).toBe(false);
		expect(screen.queryByRole('button', { name: m.load_more() })).toBeNull();
	});

	it('keeps its list where the next page did not load, and asks for that page again', async () => {
		let down = true;
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) =>
				!url.searchParams.get('cursor')
					? { items: [inboxItem('review', { id: 'd1', title: 'Eins' })], next_cursor: 'c1' }
					: down
						? problem(500, { detail: 'boom' })
						: { items: [inboxItem('review', { id: 'd2', title: 'Zwei' })], next_cursor: null },
			'GET /api/v1/inbox/summary': () => summaryOf({ review: 2 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Eins');
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(screen.getByText('Eins')).toBeTruthy();
		down = false;
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Zwei')).toBeTruthy();
		expect(screen.getByText('Eins')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		const lists = calls(api).filter((call) => /^GET \/api\/v1\/inbox(\?|$)/.test(call));
		expect(lists.map((call) => call.includes('cursor=c1'))).toEqual([false, true, true]);
	});

	it('starts over when the next page no longer follows', async () => {
		goTo('/ui/inbox?tab=done');
		let pages = 0;
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) => {
				if (url.searchParams.get('cursor')) {
					return problem(422, {
						detail: 'cursor: its document is no longer done; start from the first page'
					});
				}
				pages++;
				return pages === 1
					? { items: [inboxItem('done', { id: 'gone', title: 'Weg' })], next_cursor: 'gone' }
					: { items: [inboxItem('done', { id: 'c1', title: 'Da' })], next_cursor: null };
			},
			'GET /api/v1/inbox/summary': () => summaryOf({ done: 1 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Weg');
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		expect(await screen.findByText('Da')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		expect(calls(api).filter((call) => call === 'GET /api/v1/inbox?tab=done')).toHaveLength(2);
	});
});

const pdf = (name: string) => new File(['%PDF-1.7'], name, { type: 'application/pdf' });

function fileEntry(path: string, file: File) {
	return {
		isFile: true,
		isDirectory: false,
		name: file.name,
		fullPath: path,
		file: (resolve: (file: File) => void) => resolve(file)
	};
}

/** What a browser hands over for a drop of a folder `Scans` (a PDF, a text file, a folder with
 * another PDF) and a PDF beside it. */
function droppedFolder() {
	const inner = [fileEntry('/Scans/2026/b.pdf', pdf('b.pdf'))];
	const outer = [
		fileEntry('/Scans/a.pdf', pdf('a.pdf')),
		fileEntry('/Scans/notes.txt', new File(['hi'], 'notes.txt', { type: 'text/plain' })),
		{
			isFile: false,
			isDirectory: true,
			name: '2026',
			fullPath: '/Scans/2026',
			createReader: () => reader(inner)
		}
	];
	const reader = (entries: unknown[]) => {
		let done = false;
		return {
			readEntries(resolve: (entries: unknown[]) => void) {
				resolve(done ? [] : entries);
				done = true;
			}
		};
	};
	const roots = [
		{
			isFile: false,
			isDirectory: true,
			name: 'Scans',
			fullPath: '/Scans',
			createReader: () => reader(outer)
		},
		fileEntry('/c.pdf', pdf('c.pdf'))
	];
	return {
		types: ['Files'],
		items: roots.map((entry) => ({ kind: 'file', webkitGetAsEntry: () => entry })),
		files: [],
		dropEffect: 'none'
	};
}

describe('uploading in the inbox', () => {
	it('drops files and folders on the page into the personal space', async () => {
		const api = start([]);
		await screen.findByText(m.inbox_empty());
		expect(screen.queryByText(m.upload_drop_overlay())).toBeNull();
		await fireEvent.dragEnter(window, { dataTransfer: { types: ['Files'] } });
		expect(screen.getByText(m.upload_drop_overlay())).toBeTruthy();
		await fireEvent.drop(window, { dataTransfer: droppedFolder() });
		expect(screen.queryByText(m.upload_drop_overlay())).toBeNull();
		await waitFor(() =>
			expect(calls(api).filter((call) => call === 'POST /api/v1/documents')).toHaveLength(3)
		);
		const summary = await screen.findByRole('region', { name: m.upload_summary_label() });
		await waitFor(() =>
			expect(
				within(summary).getAllByText(
					`${m.upload_summary_uploaded({ count: 3 })}, ${m.upload_summary_skipped({ count: 1 })}`
				).length
			).toBeGreaterThan(0)
		);
		expect(within(summary).getByText('Scans/notes.txt')).toBeTruthy();
	});

	it('leaves the overlay when the files leave the page, and ignores other drags', async () => {
		start([]);
		await screen.findByText(m.inbox_empty());
		await fireEvent.dragEnter(window, { dataTransfer: { types: ['text/plain'] } });
		expect(screen.queryByText(m.upload_drop_overlay())).toBeNull();
		await fireEvent.dragEnter(window, { dataTransfer: { types: ['Files'] } });
		const overlay = screen.getByText(m.upload_drop_overlay()).closest('[role="presentation"]')!;
		await fireEvent.dragLeave(overlay);
		expect(screen.queryByText(m.upload_drop_overlay())).toBeNull();
	});

	it('offers no drop on a phone, only the button', async () => {
		phone.override(true);
		const api = start([]);
		await screen.findByText(m.inbox_empty());
		await fireEvent.dragEnter(window, { dataTransfer: { types: ['Files'] } });
		expect(screen.queryByText(m.upload_drop_overlay())).toBeNull();
		await fireEvent.drop(window, { dataTransfer: droppedFolder() });
		await settled();
		expect(calls(api)).not.toContain('POST /api/v1/documents');
		expect(screen.getByRole('button', { name: m.upload_title() })).toBeTruthy();
	});

	it("opens the dialog for U's wish in the history entry, once: Back and Forward open nothing", async () => {
		vi.mocked(goto).mockImplementation(fakeGoto);
		goTo('/ui/inbox', {}, { upload: true, by: OWNER });
		start([]);
		await screen.findByText(m.inbox_empty());
		expect(uploadDialog.open).toBe(true);
		// The wish leaves the entry in its place.
		expect(goto).toHaveBeenCalledWith('http://lekto/ui/inbox', {
			shallow: true,
			replace: true,
			state: { by: OWNER },
			persistState: true
		});
		// Away, and back to that entry: the inbox without the dialog.
		await fakeGoto('/ui/documents');
		cleanup();
		expect(uploadDialog.open).toBe(false);
		fakeBack();
		expect(testPage.state).toEqual({ by: OWNER });
		start([]);
		await screen.findByText(m.inbox_empty());
		expect(uploadDialog.open).toBe(false);
	});

	it('says that files shared with the app still wait', async () => {
		fakeCaches();
		await keepShare('0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11', [new File(['x'], 'eins.pdf')]);
		start([]);
		await screen.findByText(m.share_waiting_one());
	});

	it('uploads with the dialog into the personal space, without asking for a space or owner', async () => {
		signedIn('admin');
		const user = userEvent.setup({ applyAccept: false });
		const append = vi.spyOn(FormData.prototype, 'append');
		try {
			const api = start([]);
			await screen.findByText(m.inbox_empty());
			await user.click(screen.getByRole('button', { name: m.upload_title() }));
			const dialog = await screen.findByRole('dialog');
			expect(within(dialog).queryByRole('combobox')).toBeNull();
			// The field itself is hidden: its button stands for it.
			const field = dialog.querySelector<HTMLInputElement>('input[type="file"]')!;
			expect(within(dialog).queryAllByLabelText(m.upload_choose())).toEqual([]);
			await user.upload(field, [pdf('a.pdf'), new File(['x'], 'notes.txt')]);
			await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents'));
			// What Lekto does not take is told, not left out in silence.
			expect(uploads.items.map((item) => [item.name, item.reason])).toEqual([
				['notes.txt', 'type'],
				['a.pdf', null]
			]);
			await left('dialog');
			await waitFor(() => expect(document.body.style.pointerEvents).not.toBe('none'));
			expect(
				append.mock.calls.map(([name, value]) => [name, value instanceof File ? value.name : value])
			).toEqual([['file', 'a.pdf']]);
		} finally {
			append.mockRestore();
		}
	});
});

describe('choosing documents of the inbox to process them again', () => {
	const gas = { id: 'd1', title: 'Gas' };
	// Gas stands in two groups, Strom in one; Lekto has more under the tab than it sent.
	const REVIEW = [
		inboxItem('review', gas, { group: 'contact' }),
		inboxItem('review', { id: 'd2', title: 'Strom' }, { group: 'contact' }),
		inboxItem('review', gas, { group: 'document_type' })
	];
	const operation = (changes = {}) => operationOf({ kind: 'reprocess', total: 137, ...changes });

	function open(
		tab = 'review',
		{ waiting = 137, more = true, items = REVIEW, routes = {} as Routes } = {}
	) {
		const sent: { query: string; body: unknown }[] = [];
		const summary = summaryOf({ review: waiting, intervene: 1 });
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/inbox': (_, url) => ({
				items:
					url.searchParams.get('tab') === 'intervene'
						? [inboxItem('intervene', { id: 'd9', title: 'Wasser' })]
						: url.searchParams.has('cursor')
							? [inboxItem('review', { id: 'd3', title: 'Abfall' }, { group: 'document_type' })]
							: items,
				next_cursor: more ? 'c1' : null
			}),
			'GET /api/v1/inbox/summary': () => summary,
			'GET /api/v1/users': () => USERS,
			'GET /api/v1/spaces': () => SPACES,
			'GET /api/v1/pipeline': () => pipelineOf({ nodes: graphOf({ ocr: [], judge: ['ocr'] }) }),
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
			'POST /api/v1/documents/bulk': async (request, url) => {
				sent.push({ query: url.search, body: await request.json() });
				return operation({ status: 'running', done: 12 });
			},
			'GET /api/v1/documents/bulk/op-1': () =>
				operation({
					status: 'done',
					skipped: [{ document_id: 'd2', reason: reasonOf('being_processed', { id: 'd2' }) }]
				}),
			...routes
		});
		vi.stubGlobal('fetch', api);
		goTo(`/ui/inbox?tab=${tab}`);
		inbox.summary = summary;
		render(Page);
		return sent;
	}

	const bar = (count: number) =>
		screen.getByRole('region', { name: m.selection_selected({ count: formatNumber(count) }) });
	const boxes = (title: string) =>
		screen
			.getAllByRole<HTMLInputElement>('checkbox', { name: m.bulk_select_document({ title }) })
			.map((box) => box.checked);
	const mode = () => screen.findByRole('button', { name: m.bulk_mode(), pressed: false });
	const pick = (count: number, item: string) =>
		takeFromMenu(within(bar(count)).getByRole('button', { name: m.bulk_mode() }), item);

	/** "Neu verarbeiten …" of the bar, from the step `judge` on. */
	async function reprocess(count: number, user = userEvent.setup()) {
		await user.click(within(bar(count)).getByRole('button', { name: m.bulk_reprocess() }));
		const dialog = await screen.findByRole('dialog');
		await chooseIn(user, within(dialog).getByRole('combobox'), 'judge');
		await user.click(within(dialog).getByRole('button', { name: m.reprocess_title() }));
	}

	it('is offered where a person decides, nowhere else', async () => {
		for (const tab of ['review', 'intervene', 'new', 'processing', 'done', '']) {
			open(tab);
			await screen.findAllByRole('listitem');
			expect(screen.queryAllByRole('button', { name: m.bulk_mode() })).toHaveLength(
				['review', 'intervene'].includes(tab) ? 1 : 0
			);
			cleanup();
		}
	});

	it('marks a document in each of its groups and counts it once', async () => {
		const sent = open();
		await userEvent.click(await mode());
		expect(bar(0).textContent).toContain(m.bulk_tap_hint());
		expect(
			within(bar(0)).getByRole('button', { name: m.bulk_reprocess() }).hasAttribute('disabled')
		).toBe(true);
		await userEvent.click(screen.getAllByText('Gas')[1]);
		expect(bar(1)).toBeTruthy();
		expect(boxes('Gas')).toEqual([true, true]);
		expect(boxes('Strom')).toEqual([false]);
		await pick(1, m.bulk_select_loaded());
		expect(bar(2)).toBeTruthy();
		// Beside the label of the box a click chooses too.
		await fireEvent.click(screen.getByText('Strom').closest('li')!);
		expect(boxes('Strom')).toEqual([false]);
		await reprocess(1);
		await waitFor(() =>
			expect(sent).toEqual([
				{
					query: '',
					body: { document_ids: ['d1'], action: { kind: 'reprocess', from_node: 'judge' } }
				}
			])
		);
	});

	it('holds its action from the click on, then shows how far it has come', async () => {
		const started = held();
		open('review', { routes: { 'POST /api/v1/documents/bulk': started.route } });
		await userEvent.click(await mode());
		await userEvent.click(screen.getByText('Strom'));
		await reprocess(1);
		await waitFor(() => expect(started.asked).toBe(1));
		const action = screen.getByRole('button', { name: m.bulk_reprocess(), hidden: true });
		expect(isOff(action)).toBe(true);
		expect((action as HTMLButtonElement).disabled).toBe(false);
		started.answer(operation({ total: 1 }));
		await screen.findByText(m.bulk_running({ done: '0', total: '1' }));
		expect(action.isConnected).toBe(false);
	});

	it('takes every document under the tab, the hidden ones too, and names the skipped', async () => {
		vi.useFakeTimers({ shouldAdvanceTime: true });
		const sent = open();
		await userEvent.click(await mode());
		await pick(0, m.bulk_select_tab({ count: '137', tab: m.inbox_review() }));
		expect(bar(137).textContent).toContain(m.bulk_all_tab({ tab: m.inbox_review() }));
		expect([...boxes('Gas'), ...boxes('Strom')]).toEqual([true, true, true]);
		await reprocess(137, userEvent.setup({ advanceTimers: vi.advanceTimersByTime }));
		await waitFor(() => expect(sent).toHaveLength(1));
		const query = new URLSearchParams(sent[0].query);
		expect([query.get('inbox_tab'), query.get('hidden')]).toEqual(['review', 'any']);
		expect(sent[0].body).toEqual({
			document_ids: null,
			action: { kind: 'reprocess', from_node: 'judge' }
		});
		await waitFor(() =>
			expect(bar(137).textContent).toContain(m.bulk_running({ done: '12', total: '137' }))
		);
		// Done: the mode stays with nothing chosen, and the bar keeps the way to the skipped.
		await vi.advanceTimersByTimeAsync(POLL);
		await waitFor(() => expect(bar(0).textContent).toContain(m.bulk_skipped({ count: '1' })));
		render(BulkSkipped); // the app's layout shows it
		onTestFinished(() => skippedDialog.close());
		await userEvent.click(within(bar(0)).getByRole('button', { name: m.bulk_details() }));
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		expect(dialog.textContent).toContain('Strom'); // by the title the list has, without asking
	});

	it('reads the list once after an action, its last events and its end together', async () => {
		const send = streamEvents();
		onTestFinished(() => events.stop());
		FakeEventSource.last.onopen?.();
		vi.useFakeTimers({ shouldAdvanceTime: true });
		open();
		await userEvent.click(await mode());
		await userEvent.click(screen.getByText('Strom'));
		const lists = () =>
			calls(fetch as ReturnType<typeof fakeApi>).filter((call) =>
				call.startsWith('GET /api/v1/inbox?')
			).length;
		await reprocess(1, userEvent.setup({ advanceTimers: vi.advanceTimersByTime }));
		await screen.findByRole('progressbar');
		const before = lists();
		send('document.lane_changed', { document_id: 'd1' });
		await vi.advanceTimersByTimeAsync(POLL);
		await waitFor(() => expect(screen.queryByRole('progressbar')).toBeNull());
		expect(lists()).toBe(before);
		await vi.advanceTimersByTimeAsync(5000);
		expect(lists()).toBe(before + 1);
	});

	it('keeps the loaded ones when one is taken out of all', async () => {
		open();
		await userEvent.click(await mode());
		await pick(0, m.bulk_select_tab({ count: '137', tab: m.inbox_review() }));
		await userEvent.click(screen.getByText('Strom'));
		expect(bar(1)).toBeTruthy();
		expect([...boxes('Gas'), ...boxes('Strom')]).toEqual([true, true, false]);
	});

	it('offers all only beyond the loaded ones and up to what one action takes', async () => {
		for (const [waiting, more, hint] of [
			[2, false, m.bulk_tap_hint()],
			[MAX_DOCUMENTS + 1, true, m.bulk_tab_limit({ max: formatNumber(MAX_DOCUMENTS) })]
		] as const) {
			open('review', { waiting, more });
			await userEvent.click(await mode());
			expect(bar(0).textContent).toContain(hint);
			await fireEvent.keyDown(within(bar(0)).getByRole('button', { name: m.bulk_mode() }), {
				key: 'Enter'
			});
			await screen.findByRole('menuitem', { name: m.bulk_select_loaded() });
			const all = m.bulk_select_tab({ count: formatNumber(waiting), tab: m.inbox_review() });
			expect(screen.queryByRole('menuitem', { name: all })).toBeNull();
			cleanup();
		}
	});

	it('offers all where more are loaded than one action takes by id', async () => {
		const count = MAX_CHOSEN + 1;
		const items = Array.from({ length: count }, (_, at) =>
			inboxItem('review', { id: `n${at}`, title: `Nr. ${at}` }, { group: 'contact' })
		);
		const sent = open('review', { waiting: count, more: false, items });
		await userEvent.click(await mode());
		await pick(0, m.bulk_select_loaded());
		const act = () => within(bar(count)).getByRole('button', { name: m.bulk_reprocess() });
		expect(act().hasAttribute('disabled')).toBe(true);
		expect(bar(count).textContent).toContain(
			m.bulk_chosen_limit({ max: formatNumber(MAX_CHOSEN) })
		);
		await pick(count, m.bulk_select_tab({ count: formatNumber(count), tab: m.inbox_review() }));
		expect(act().hasAttribute('disabled')).toBe(false);
		await reprocess(count);
		await waitFor(() => expect(sent).toHaveLength(1));
		expect(sent[0].query).toContain('inbox_tab=review');
	});

	it('keeps the pages and the choice over a reconnect', async () => {
		open();
		await userEvent.click(await mode());
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		await userEvent.click(await screen.findByText('Abfall'));
		await userEvent.click(screen.getByText('Strom'));
		const lists = () =>
			calls(fetch as ReturnType<typeof fakeApi>).filter((call) =>
				call.startsWith('GET /api/v1/inbox?')
			);
		const asked = lists().length;
		events.generation += 1;
		await waitFor(() => expect(lists()).toHaveLength(asked + 2));
		await settled();
		expect(bar(2)).toBeTruthy();
		expect([...boxes('Strom'), ...boxes('Abfall')]).toEqual([true, true]);
	});

	it('lets go of what has left the list with the next page asked for meanwhile', async () => {
		const again = held();
		const first = { items: REVIEW, next_cursor: 'c1' };
		open('review', { routes: { 'GET /api/v1/inbox': inTurn(() => first, again.route) } });
		await userEvent.click(await mode());
		await pick(0, m.bulk_select_loaded());
		expect(bar(2)).toBeTruthy();
		events.generation += 1;
		await waitFor(() => expect(again.asked).toBe(1));
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		again.answer(first, 0);
		const water = inboxItem('review', { id: 'd3', title: 'Abfall' }, { group: 'document_type' });
		again.answer({ items: [REVIEW[0], REVIEW[2], water], next_cursor: null }, 1);
		await screen.findByText('Abfall');
		expect(screen.queryByText('Strom')).toBeNull();
		await waitFor(() => expect(bar(1)).toBeTruthy());
		expect([...boxes('Gas'), ...boxes('Abfall')]).toEqual([true, true, false]);
	});

	it('keeps a chosen one that moved behind the last shown with the next page asked for meanwhile', async () => {
		const again = held();
		const named = (id: string) =>
			inboxItem('review', { id, title: id }, { group: 'document_type' });
		const first = { items: ['Gas', 'Strom', 'Wasser'].map(named), next_cursor: 'c1' };
		open('review', { routes: { 'GET /api/v1/inbox': inTurn(() => first, again.route) } });
		await userEvent.click(await mode());
		await pick(0, m.bulk_select_loaded());
		expect(bar(3)).toBeTruthy();
		events.generation += 1;
		await waitFor(() => expect(again.asked).toBe(1));
		await userEvent.click(screen.getByRole('button', { name: m.load_more() }));
		again.answer(first, 0);
		// Four new ones came before them: the last of the chosen ones stands on a page not loaded.
		again.answer({ items: ['Neu 1', 'Neu 2', 'Neu 3'].map(named), next_cursor: 'c1' }, 1);
		await waitFor(() => expect(again.asked).toBe(3));
		again.answer({ items: ['Neu 4', 'Gas', 'Strom'].map(named), next_cursor: 'c2' }, 2);
		await screen.findByText('Neu 4');
		expect(screen.queryByText('Wasser')).toBeNull();
		await settled();
		expect(bar(3)).toBeTruthy();
	});

	it('keeps what is chosen while an action runs, and lets go of what it took', async () => {
		vi.useFakeTimers({ shouldAdvanceTime: true });
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		open();
		await user.click(await mode());
		await user.click(screen.getByText('Strom'));
		await reprocess(1, user);
		// The bar counts what the action took, not what is chosen meanwhile.
		await waitFor(() =>
			expect(bar(137).textContent).toContain(m.bulk_running({ done: '12', total: '137' }))
		);
		await fireEvent.click(screen.getAllByText('Gas')[0].closest('li')!);
		await vi.advanceTimersByTimeAsync(POLL);
		await waitFor(() => expect(bar(1)).toBeTruthy());
		expect([...boxes('Gas'), ...boxes('Strom')]).toEqual([true, true, false]);
	});

	it('starts with X on a document and ends with the tab', async () => {
		open();
		await screen.findByText('Strom');
		await fireEvent.keyDown(document.body, { key: 'j' });
		await fireEvent.keyDown(document.activeElement!, { key: 'x' });
		await waitFor(() => expect(boxes('Gas')).toEqual([true, true]));
		goTo('/ui/inbox?tab=intervene');
		await screen.findByText('Wasser');
		await mode();
		expect(screen.queryByRole('checkbox')).toBeNull();
		await userEvent.click(await mode());
		expect(bar(0)).toBeTruthy();
	});
});

describe('the old address of a document in the inbox', () => {
	it('leads to the document, as come from the inbox', () => {
		expect(() => load({ params: { id: 'n1' } } as never)).toThrow(
			expect.objectContaining({ status: 307, location: '/ui/documents/n1?from=inbox' })
		);
	});
});
