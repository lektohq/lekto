// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { goto } from '$app/navigation';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { returnTo } from '#lib/return-to.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session, type User } from '#lib/session.svelte.ts';
import {
	acceptedOf,
	inboxItem,
	openCheck,
	openNode,
	OWNER,
	summaryOf
} from '#lib/testing/documents.ts';
import { memberOf, spaceOf, userOf } from '#lib/testing/master-data.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { leave } from '#lib/testing/leaving.ts';
import { followsReach } from '#lib/testing/reach.ts';
import {
	calls,
	fakeApi,
	held,
	holdReads,
	masterData,
	noContent,
	problem
} from '#lib/testing/api.ts';
import { uploads } from '#lib/upload.svelte.ts';
import { keepShare } from '#lib/shared-files.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import Page from './+page.svelte';
import { fakeBack, fakeGoto, goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left } from '#lib/testing/layers.ts';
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
		expect(await screen.findByText(text())).toBeTruthy();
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
			summaryOf({ review: 1, new: 1, groups: { contact: 1, document_type: 1, new: 1 } })
		);
		const contact = await screen.findByRole('region', { name: m.inbox_group_contact() });
		const type = screen.getByRole('region', { name: m.inbox_group_document_type() });
		expect(within(contact).getByRole('heading').textContent).toContain('1');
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
		await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		await waitFor(() => expect(document.body.style.pointerEvents).not.toBe('none'));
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
		const user = userEvent.setup();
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
			await user.upload(field, [pdf('a.pdf')]);
			await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents'));
			await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
			await waitFor(() => expect(document.body.style.pointerEvents).not.toBe('none'));
			expect(
				append.mock.calls.map(([name, value]) => [name, value instanceof File ? value.name : value])
			).toEqual([['file', 'a.pdf']]);
		} finally {
			append.mockRestore();
		}
	});
});
