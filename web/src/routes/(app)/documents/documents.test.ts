// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { tick } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto } from '$app/navigation';
import { POLL } from '#lib/bulk.svelte.ts';
import { MAX_DOCUMENTS, MAX_HITS } from '#lib/bulk.ts';
import { DUE_SOON_DAYS } from '#lib/card-fields.ts';
import { rememberPageSize, rememberedPageSize } from '#lib/page-size.ts';
import { signIn } from '#lib/testing/session.ts';
import { events } from '#lib/events.svelte.ts';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { formatDate, quoted } from '#lib/i18n.ts';
import { forgetMeaningSearch } from '#lib/meaning-search.ts';
import {
	filtersCollapsed,
	rememberFilters,
	rememberFiltersCollapsed,
	rememberLayout,
	rememberSort,
	rememberedFilters,
	sortLabel,
	sortOf
} from '#lib/listing.ts';
import { desktop } from '#lib/desktop.svelte.ts';
import { NO_FILTERS } from '#lib/filters.ts';
import { formatMoney, formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { returnTo } from '#lib/return-to.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { SLOW_AFTER } from '#lib/search-note.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import {
	documentOf,
	laneOf,
	lensOf,
	listedOf,
	operationOf,
	OWNER,
	searchPageOf,
	streamDocumentOf
} from '#lib/testing/documents.ts';
import { contactOf, fieldOf } from '#lib/testing/master-data.ts';
import { pipelineOf } from '#lib/testing/pipeline.ts';
import { arrive, leave } from '#lib/testing/leaving.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { filterConditionOf } from '#lib/testing/refs.ts';
import {
	calls,
	fakeApi,
	held,
	holdReads,
	masterData,
	noContent,
	problem,
	sentTo,
	type Routes
} from '#lib/testing/api.ts';
// The page loads it when it first opens; no test waits for that.
import '#lib/components/LensEditor.svelte';
import Page from './+page.svelte';
import { navigating } from '#lib/testing/app-state.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { fakeBack, fakeGoto, goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import {
	elapse,
	elapseUntil,
	FAR_EAST,
	fakeTime,
	fixedDate,
	settled as answered,
	turn
} from '#lib/testing/time.ts';
import { left, takeFromMenu, openMenu } from '#lib/testing/layers.ts';
import { optionsOf } from '#lib/testing/select.ts';

/** No document in any facet. */
const NO_FACETS = {
	total: 0,
	contacts: [],
	document_types: [],
	contact_groups: [],
	document_type_groups: [],
	topics: [],
	tags: [],
	years: [],
	undated: 0
};

/** The years of the facets, one document in each. */
const yearsOf = (...years: number[]) =>
	[...new Set(years)].map((year) => ({ year, count: 1, months: [] }));

/** Why a search went by words alone: its meaning came too late. */
const TOO_LATE = reasonOf('search_embed_timeout', { seconds: 5 });

/** The fake API of the archive page: the master data, the lenses, the pipeline, an empty list
 * with its count and facets, then `routes`. */
function archiveApi(routes: Routes = {}) {
	return fakeApi({
		...masterData(),
		'GET /api/v1/documents/count': () => ({ total: 0 }),
		'GET /api/v1/documents/trash/count': () => ({ total: 0 }),
		'GET /api/v1/documents/facets': () => NO_FACETS,
		'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
		'GET /api/v1/lenses': () => [],
		'POST /api/v1/documents/search': () => searchPageOf(),
		'GET /api/v1/pipeline': () => pipelineOf(),
		...routes
	});
}

/** What the editor of the pages is opened with: it stands in by what the page gives it. */
const editor = vi.hoisted(() => ({
	given: null as null | {
		open: boolean;
		document: { id: string };
		mergeWith: { id: string }[];
		onedited: () => void;
	}
}));
vi.mock('#lib/components/document/PageEditorOnDemand.svelte', () => ({
	default: (_at: unknown, props: typeof editor.given) => {
		editor.given = props;
	}
}));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
// The history entry (`page.state`): the words of a search stand there, never in the URL.
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

/** The options of a navigation of the list that searches for `words`. */
const searching = (words: string, options: object = { reset: false }) => ({
	...options,
	state: { words, by: OWNER },
	persistState: true
});
/** Those of one that goes on listing, in the sort that shows. */
const listing = (options: object = { reset: false }) => ({
	...options,
	state: { words: '', sort: '-document_date', by: OWNER },
	persistState: true
});

/** The addresses `asked` without their queries, sorted. */
const pathsOf = (asked: string[]) => asked.map((call) => call.split('?')[0]).toSorted();
/** What `asked` holds more than once. */
const repeated = (asked: string[]) => asked.filter((call, at) => asked.indexOf(call) !== at);
/** That the meaning of a search came too late, as the queries read it: with an ordinary space for
 * the no-break one. */
const tooLate = () => m.reason_search_embed_timeout({ seconds: '5' }).replace(/\s+/g, ' ');

beforeEach(() => {
	forgetMeaningSearch();
	testPage.url = new URL('http://lekto/ui/documents');
	testPage.state = {};
	signIn('user', { id: OWNER });
	// Rows: their mark stands beside their link (the grid's is tested with the card).
	rememberLayout('list');
});

afterEach(() => {
	events.stop();
	session.clear();
});

describe('the archive page', () => {
	/** The page on an open event stream, the waits for a burst passing at once: the addresses it
	 * asked the API for as it `opened`, and those it asks for after `act` (`asked(act)`). */
	async function follow(routes: Routes = {}) {
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Eins' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 }),
			'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }),
			'GET /api/v1/lenses': () => [lensOf({ filter: { tag_ids: ['t1'] } })],
			...routes
		});
		vi.stubGlobal('fetch', api);
		fakeTime();
		const send = streamEvents();
		FakeEventSource.last.onopen?.();
		render(Page);
		const quiet = async () => {
			await elapse(1000);
			await waitFor(() =>
				expect(api.mock.settledResults.some((result) => result.type === 'incomplete')).toBe(false)
			);
		};
		await quiet();
		const opened = calls(api);
		const asked = async (act: () => unknown) => {
			const from = calls(api).length;
			await act();
			await quiet();
			return calls(api).slice(from);
		};
		return { send, opened, asked };
	}

	it.each([
		['the list', ''],
		['the stream', '?layout=stream'],
		['a lens', '?lens=l1&tag=t1']
	])('asks for each address once as it opens (%s)', async (_what, search) => {
		testPage.url = new URL(`http://lekto/ui/documents${search}`);
		const { opened } = await follow();
		expect(repeated(opened)).toEqual([]);
		// All of it: how many "all documents" and the lens hold, the values and the years.
		expect(opened).toContain('GET /api/v1/documents/count');
		expect(opened).toContain('GET /api/v1/documents/count?tag_id=t1');
		expect(opened).toContain('GET /api/v1/documents/facets');
		// The list only where it stands.
		const listed = pathsOf(opened).includes('GET /api/v1/documents');
		expect(listed).toBe(!search.includes('stream'));
	});

	it.each(['list', 'stream'] as const)(
		'reads what the remembered filters leave, and nothing before (%s)',
		async (layout) => {
			rememberLayout(layout);
			rememberFilters({ ...NO_FILTERS, tags: ['t1'] }, OWNER);
			vi.mocked(goto).mockImplementation(fakeGoto);
			onTestFinished(() => void vi.mocked(goto).mockReset());
			const { opened } = await follow();
			expect(repeated(opened)).toEqual([]);
			const path = layout === 'list' ? '/documents?' : '/documents/stream?';
			const read = opened.filter((call) => call.startsWith(`GET /api/v1${path}`));
			expect(read).toHaveLength(1);
			expect(read[0]).toContain('tag_id=t1');
		}
	);

	it.each(['list', 'stream'] as const)(
		'reads a lens opened by a link only in its own layout (%s)',
		async (layout) => {
			rememberLayout(layout === 'list' ? 'stream' : 'list');
			testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1');
			const { opened } = await follow({
				'GET /api/v1/lenses': () => [lensOf({ layout, filter: { tag_ids: ['t1'] } })]
			});
			expect(repeated(opened)).toEqual([]);
			expect(pathsOf(opened).includes('GET /api/v1/documents')).toBe(layout === 'list');
			expect(pathsOf(opened).includes('GET /api/v1/documents/stream')).toBe(layout === 'stream');
		}
	);

	it.each([
		['the list', ''],
		['the stream', '?layout=stream'],
		['a lens with a sum', '?lens=l1&tag=t1'],
		['a search', '', 'Strom']
	])(
		'shows and counts what all users have while an admin includes them, and only then (%s)',
		async (_what, search, words?: string) => {
			signIn('admin', { id: OWNER });
			testPage.url = new URL(`http://lekto/ui/documents${search}`);
			if (words) testPage.state = { words, by: OWNER };
			const api = archiveApi({
				'GET /api/v1/fields': () => [fieldOf({ id: 'f2', data_type: 'amount' })],
				'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }),
				'GET /api/v1/documents/sums': () => ({ sums: [] }),
				'GET /api/v1/lenses': () => [
					lensOf({ filter: { tag_ids: ['t1'] }, card_field_ids: ['f2'] })
				]
			});
			vi.stubGlobal('fetch', api);
			render(Page);
			await followsReach(api);
		}
	);

	it('asks for each address once when an admin switches the reach', async () => {
		signIn('admin', { id: OWNER });
		onTestFinished(() => scope.set(false));
		const { asked } = await follow();
		const switched = await asked(() => scope.set(true));
		expect(repeated(switched)).toEqual([]);
		expect(switched).toContain('GET /api/v1/documents/count?all_users=true');
		expect(switched).toContain('GET /api/v1/documents/facets?all_users=true');
	});

	it('asks for the numbers of now with each list and page one goes to', async () => {
		const { asked } = await follow();
		await asked(() => goTo('/ui/documents?tag=t1'));
		// Back in the list before: what was counted then may have changed.
		expect(pathsOf(await asked(() => goTo('/ui/documents')))).toEqual([
			'GET /api/v1/documents',
			'GET /api/v1/documents/count',
			'GET /api/v1/documents/facets'
		]);
		expect(pathsOf(await asked(() => goTo('/ui/documents?page=2')))).toEqual([
			'GET /api/v1/documents',
			'GET /api/v1/documents/count'
		]);
	});

	it('asks for its numbers only when an event may change them', async () => {
		const { send, asked } = await follow();
		// A step of a document the page does not show: nothing.
		expect(
			await asked(() => {
				send('document.node_started', { document_id: 'elsewhere' });
				send('document.node_completed', { document_id: 'elsewhere' });
			})
		).toEqual([]);

		// A step of one it shows: its rows, no number.
		const step = await asked(() => send('document.node_completed', { document_id: 'd1' }));
		expect(pathsOf(step)).toEqual(['GET /api/v1/documents']);

		// What may change the hits: the numbers too, each once.
		const change = await asked(() => send('document.lane_changed', { document_id: 'elsewhere' }));
		expect(pathsOf(change)).toEqual([
			'GET /api/v1/documents',
			'GET /api/v1/documents/count', // of "all documents", which the list shows
			'GET /api/v1/documents/count', // of the lens
			'GET /api/v1/documents/facets',
			'GET /api/v1/documents/trash/count'
		]);
		expect(repeated(change)).toEqual([]);
	});

	it('reads its rows every few seconds while events come without a pause', async () => {
		const { send, asked } = await follow();
		const all = await asked(async () => {
			for (let at = 0; at < 7000; at += 200) {
				send('document.updated', { document_id: 'd1' });
				await elapse(200);
			}
		});
		// After three seconds, after six and after the last.
		expect(pathsOf(all).filter((path) => path === 'GET /api/v1/documents')).toHaveLength(3);
	});

	it.each(['list', 'stream'] as const)(
		'reads after a reconnect all that an event reads which changes numbers (%s)',
		async (layout) => {
			rememberLayout(layout);
			const { send, asked } = await follow();
			const byEvent = await asked(() => send('document.updated', { document_id: 'd1' }));
			expect(byEvent).toContain('GET /api/v1/documents/trash/count');
			// The stream or the list, whichever stands.
			expect(pathsOf(byEvent).includes('GET /api/v1/documents/stream')).toBe(layout === 'stream');
			expect(pathsOf(byEvent).includes('GET /api/v1/documents')).toBe(layout === 'list');
			expect(await asked(() => FakeEventSource.last.onopen?.())).toEqual(byEvent);
		}
	);

	it('reads the list when it comes back from the stream', async () => {
		rememberLayout('stream');
		const { asked } = await follow();
		expect(screen.queryByText('Eins')).toBeNull();
		expect(pathsOf(await asked(() => goTo('/ui/documents?layout=list')))).toEqual([
			'GET /api/v1/documents',
			'GET /api/v1/documents/count'
		]);
		expect(screen.getByText('Eins')).toBeTruthy();
	});

	describe('comes back to the place it was left at', () => {
		// The page goes to its place itself, once the list or the stream stands.
		const listed = () => ({
			items: [listedOf({ id: 'd1', title: 'Eins' }), listedOf({ id: 'd2', title: 'Zwei' })],
			next_cursor: null
		});
		const streamed = () => ({
			lanes: [
				laneOf(
					listed().items.map(({ id, title }) => streamDocumentOf(id, '2026-10-01', { title })),
					{ kind: 'single' }
				)
			],
			truncated: false
		});

		function serve(layout: 'list' | 'stream' = 'list') {
			const documents = held();
			const scrolled: { y: number; rows: number }[] = [];
			vi.stubGlobal('scrollTo', (_x: number, y: number) =>
				scrolled.push({ y, rows: screen.queryAllByText(/^(Eins|Zwei)$/).length })
			);
			rememberLayout(layout);
			const [route, found] =
				layout === 'list'
					? ['GET /api/v1/documents', listed()]
					: ['GET /api/v1/documents/stream', streamed()];
			vi.stubGlobal('fetch', archiveApi({ [route]: documents.route }));
			return { scrolled, answer: () => documents.answer(found) };
		}

		it.each(['list', 'stream'] as const)(
			'by the way back of a document: the place in its history entry (%s)',
			async (layout) => {
				fakeTime(); // a while passes at once before the documents come
				const { scrolled, answer } = serve(layout);
				testPage.state = { place: { y: 1500 }, by: OWNER };
				render(Page);
				await elapse(1000);
				expect(scrolled).toEqual([]); // not before they stand
				answer();
				await elapseUntil(() => screen.getByText('Eins'));
				await elapse(1000);
				expect(scrolled).toEqual([{ y: 1500, rows: 2 }]);
			}
		);

		it('gives the way back of a document this place', async () => {
			const { answer } = serve();
			render(Page);
			answer();
			await screen.findByText('Zwei');
			vi.stubGlobal('scrollY', 700);
			leave(new URL('http://lekto/ui/documents/d2'));
			expect(returnTo.state.place).toEqual({ y: 700 });
		});

		it('with the focus on the document one comes back from, J going on from it', async () => {
			const { answer } = serve();
			returnTo.rememberDocument('d1', ['d1', 'd2']);
			testPage.state = { place: { y: 0 }, by: OWNER };
			render(Page);
			answer();
			const focused = () =>
				document.activeElement?.closest<HTMLElement>('[data-list-item]')?.dataset.listItem;
			await waitFor(() => expect(focused()).toBe('d1'));
			await userEvent.keyboard('j');
			expect(focused()).toBe('d2');
		});

		it('by the back button: the place in the snapshot', async () => {
			const { scrolled, answer } = serve();
			vi.stubGlobal('scrollY', 1200);
			const { component } = render(Page);
			const { snapshot } = component as unknown as {
				snapshot: { capture: () => unknown; restore: (kept: unknown) => void };
			};
			expect(snapshot.capture()).toEqual({ y: 1200 });
			snapshot.restore({ y: 1200 });
			answer();
			await waitFor(() => expect(scrolled).toEqual([{ y: 1200, rows: 2 }]));
		});

		it('in the stream once the lanes of its own filters stand, not those of the ones one left', async () => {
			rememberLayout('stream');
			vi.mocked(goto).mockImplementation(fakeGoto);
			onTestFinished(() => void vi.mocked(goto).mockReset());
			const lanes = held();
			const scrolled: [number, string | undefined][] = [];
			const shown = () => screen.queryByText(/^Bahn/)?.textContent;
			vi.stubGlobal('scrollTo', (_x: number, y: number) => scrolled.push([y, shown()]));
			vi.stubGlobal('fetch', archiveApi({ 'GET /api/v1/documents/stream': lanes.route }));
			const answer = async (title: string, at: number) => {
				await waitFor(() => expect(lanes.asked).toBe(at + 1));
				const document = streamDocumentOf('d1', '2026-10-01', { title });
				lanes.answer({ lanes: [laneOf([document], { kind: 'single' })], truncated: false }, at);
				await screen.findByText(title);
			};
			goTo('/ui/documents?tag=t1');
			const { component } = render(Page);
			const { snapshot } = component as unknown as {
				snapshot: { restore: (kept: unknown) => void };
			};
			await answer('Bahn von t1', 0);
			await fakeGoto('?tag=t2');
			await answer('Bahn von t2', 1);
			fakeBack();
			await tick();
			snapshot.restore({ y: 1500 });
			await answer('Bahn von t1', 2);
			await waitFor(() => expect(scrolled).toEqual([[1500, 'Bahn von t1']]));
		});

		it('stays at the top when opened otherwise', async () => {
			fakeTime(); // a while passes at once after the list came
			const { scrolled, answer } = serve();
			render(Page);
			answer();
			await elapseUntil(() => screen.getByText('Eins'));
			await elapse(1000);
			expect(scrolled).toEqual([]);
		});
	});

	it('lists without lanes and upload, and marks what stands in the inbox', async () => {
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [
					listedOf({ id: 'd1', title: 'Wartet', lane: 'red', in_inbox: true }),
					listedOf({ id: 'd2', title: 'Abgelegt', lane: 'green', in_inbox: false })
				],
				next_cursor: null
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const waiting = (await screen.findByText('Wartet')).closest('li')!;
		const filed = screen.getByText('Abgelegt').closest('li')!;
		expect(within(waiting).getByRole('link', { name: m.in_inbox() }).getAttribute('href')).toBe(
			'/ui/documents/d1?from=inbox'
		);
		expect(within(filed).queryByRole('link', { name: m.in_inbox() })).toBeNull();
		expect(document.querySelector('[data-lane]')).toBeNull();
		expect(screen.queryByRole('button', { name: m.upload_title() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.lane_red() })).toBeNull();
		// No lane goes to the API, even from an older link.
		expect(calls(api).find((call) => call.startsWith('GET /api/v1/documents'))).not.toContain(
			'lane'
		);
	});

	it('opens a document in the Beam, paging through the documents of the page', async () => {
		testPage.state = { words: '', by: OWNER };
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [listedOf({ id: 'd1', title: 'Eins' }), listedOf({ id: 'd2', title: 'Zwei' })],
					next_cursor: null
				})
			})
		);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Zwei');
		// The document's link itself shows it (Enter, a click, a tap); a double click opens it.
		const link = screen.getByRole('link', { name: /Zwei/ });
		expect(link.getAttribute('aria-haspopup')).toBe('dialog');
		link.focus();
		await user.keyboard('{Enter}');
		expect(goto).toHaveBeenLastCalledWith('http://lekto/ui/documents', {
			shallow: true,
			state: {
				words: '',
				by: OWNER,
				beam: { ids: ['d1', 'd2'], index: 1, origin: 'list', from: m.nav_documents() }
			},
			persistState: true
		});
	});

	it('opens a hit of a search in the Beam with where its words stand', async () => {
		testPage.state = { words: 'Strom', by: OWNER };
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'POST /api/v1/documents/search': () =>
					searchPageOf([
						listedOf({ id: 'd1', title: 'Eins' }),
						listedOf({ id: 'd2', title: 'Zwei' })
					])
			})
		);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Zwei');
		screen.getByRole('link', { name: /Zwei/ }).focus();
		await user.keyboard('{Enter}');
		const source = { kind: 'search', words: 'Strom' };
		expect(goto).toHaveBeenLastCalledWith('http://lekto/ui/documents', {
			shallow: true,
			state: {
				words: 'Strom',
				by: OWNER,
				beam: { ids: ['d1', 'd2'], index: 1, origin: 'list', from: m.nav_documents(), source }
			},
			persistState: true
		});
	});

	it('stands the documents by month while sorted by a date, last those without one', async () => {
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [
						listedOf({ id: 'd1', title: 'Strom', document_date: '2026-10-01' }),
						listedOf({ id: 'd2', title: 'Lohn', document_date: '2026-09-30' }),
						listedOf({ id: 'd3', title: 'Lose', document_date: null })
					],
					next_cursor: null
				})
			})
		);
		render(Page);
		await screen.findByText('Strom');
		// The list's headings, not those of the filters beside it.
		const listHeadings = () =>
			screen.queryAllByRole('heading', { level: 2 }).filter((h) => !h.closest('aside'));
		const headings = listHeadings().map((h) => h.textContent?.trim());
		expect(headings).toEqual([
			formatDate(new Date(2026, 9, 1), { month: 'long', year: 'numeric' }),
			formatDate(new Date(2026, 8, 1), { month: 'long', year: 'numeric' }),
			m.documents_no_date()
		]);
		const october = screen.getByRole('region', { name: headings[0] });
		expect(within(october).getByText('Strom')).toBeTruthy();
		expect(within(october).queryByText('Lohn')).toBeNull();
	});

	it('shows one page of 50 at a time, the page in the link', async () => {
		testPage.url = new URL('http://lekto/ui/documents?sort=title&page=2');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd51', title: 'Strom', document_date: '2026-10-01' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Strom');
		const listed = calls(api).filter((call) => call.startsWith('GET /api/v1/documents?'));
		expect(listed.at(-1)).toContain('offset=50');
		expect(listed.at(-1)).toContain('limit=50');
		const pages = screen.getByRole('navigation', { name: m.pagination_label() });
		await userEvent.click(
			within(pages).getByRole('button', { name: m.pagination_page({ page: '3' }) })
		);
		// A page turned shows from its top.
		expect(goto).toHaveBeenLastCalledWith(
			'?sort=title&page=3',
			searching('', { replace: false, reset: true })
		);
	});

	it('asks for the page of the link again when it did not load', async () => {
		testPage.url = new URL('http://lekto/ui/documents?page=2');
		let down = true;
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': (_: Request, url: URL) =>
					down
						? problem(500, { detail: 'boom' })
						: {
								items: [listedOf({ id: 'd1', title: `Ab ${url.searchParams.get('offset')}` })],
								next_cursor: null
							},
				'GET /api/v1/documents/count': () => ({ total: 120 })
			})
		);
		render(Page);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		down = false;
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Ab 50')).toBeTruthy();
		expect(goto).not.toHaveBeenCalled();
	});

	it('loads the page shown again after a reconnect of the event stream, not the first', async () => {
		testPage.url = new URL('http://lekto/ui/documents?sort=title&page=2');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd51', title: 'Strom', document_date: '2026-10-01' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 })
		});
		vi.stubGlobal('fetch', api);
		events.useFactory((url) => new FakeEventSource(url) as unknown as EventSource);
		events.start(() => {});
		FakeEventSource.last.onopen?.();
		render(Page);
		await screen.findByText('Strom');
		const listed = () => calls(api).filter((call) => call.startsWith('GET /api/v1/documents?'));
		expect(listed()).toHaveLength(1);
		// The stream opens again after a break.
		FakeEventSource.last.onopen?.();
		await waitFor(() => expect(listed()).toHaveLength(2));
		expect(listed().at(-1)).toContain('offset=50');
		expect(goto).not.toHaveBeenCalled();
	});

	// Opens two menus and a dialog and follows a poll.
	it('chooses in the selection mode: the page, then every hit, and confirms them all', async () => {
		// The clock is faked so the poll that follows the action comes at once.
		vi.useFakeTimers({ shouldAdvanceTime: true });
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const sent: unknown[] = [];
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom' }), listedOf({ id: 'd2', title: 'Gas' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 }),
			'POST /api/v1/documents/bulk': async (request, url) => {
				sent.push({ query: url.search, body: await request.json() });
				return operationOf({ total: 120 });
			},
			'GET /api/v1/documents/bulk/op-1': () =>
				operationOf({ status: 'done', total: 120, unchanged: 2 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Strom');
		// Outside the mode: no boxes, no bar, the cards are links.
		expect(
			screen.queryByRole('checkbox', { name: m.bulk_select_document({ title: 'Gas' }) })
		).toBeNull();
		const mode = screen.getAllByRole('button', { name: m.bulk_mode() })[0];
		await user.click(mode);
		expect(mode.getAttribute('aria-pressed')).toBe('true');
		const empty = screen.getByRole('region', { name: m.selection_selected({ count: '0' }) });
		expect(empty.textContent).toContain(m.bulk_tap_hint());
		expect(
			within(empty).getByRole('button', { name: m.field_tags() }).hasAttribute('disabled')
		).toBe(true);

		const choose = async (item: string) => {
			const bar = screen.getByRole('region', { name: /ausgewählt|selected/ });
			const chooser = within(bar).getByRole('button', { name: m.bulk_mode() });
			await takeFromMenu(chooser, item);
		};
		await choose(m.bulk_select_page());
		screen.getByRole('region', { name: m.selection_selected({ count: '2' }) });
		const gas = screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Gas' }) });
		expect((gas as HTMLInputElement).checked).toBe(true);
		await choose(m.bulk_select_all({ count: formatNumber(120) }));
		const all = screen.getByRole('region', {
			name: m.selection_selected({ count: formatNumber(120) })
		});
		expect(all.textContent).toContain(m.bulk_all_hits());

		await takeFromMenu(within(all).getByRole('button', { name: m.bulk_more() }), m.bulk_confirm());
		await elapseUntil(() => expect(sent).toHaveLength(1));
		expect(sent[0]).toEqual({
			query: '',
			body: { document_ids: null, action: { kind: 'confirm' } }
		});
		// The bar follows the action until it ends; then the choice is let go.
		await vi.advanceTimersByTimeAsync(POLL);
		await elapseUntil(() =>
			expect(
				screen.queryByRole('region', { name: m.selection_selected({ count: formatNumber(120) }) })
			).toBeNull()
		);
		// The mode stays: nothing chosen any more.
		screen.getByRole('region', { name: m.selection_selected({ count: '0' }) });
		await choose(m.bulk_mode_end());
		expect(screen.queryByRole('region', { name: m.selection_selected({ count: '0' }) })).toBeNull();
		expect(
			screen.queryByRole('checkbox', { name: m.bulk_select_document({ title: 'Gas' }) })
		).toBeNull();
	});

	it('chooses a document by a tap on it, and puts it in the trash without asking', async () => {
		const sent: unknown[] = [];
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom' }), listedOf({ id: 'd2', title: 'Gas' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 2 }),
			'POST /api/v1/documents/bulk': async (request) => {
				sent.push(await request.json());
				return operationOf({ id: 'op-2', kind: 'delete', total: 1 });
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Gas');
		await userEvent.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		// In the mode the card is the label of its box: a tap on its title chooses it.
		await userEvent.click(screen.getByText('Gas'));
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '1' }) });
		await takeFromMenu(within(bar).getByRole('button', { name: m.bulk_more() }), m.trash_move());
		expect(screen.queryByRole('alertdialog')).toBeNull();
		await waitFor(() =>
			expect(sent).toEqual([{ document_ids: ['d2'], action: { kind: 'delete' } }])
		);
	});

	/** The list with "Strom" and "Gas", the selection mode on and an action that ends at the next
	 * poll; `confirm` starts it on what is chosen. */
	async function acting() {
		vi.useFakeTimers({ shouldAdvanceTime: true });
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom' }), listedOf({ id: 'd2', title: 'Gas' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 }),
			'POST /api/v1/documents/bulk': () => operationOf({ total: 1 }),
			'GET /api/v1/documents/bulk/op-1': () => operationOf({ status: 'done', total: 1 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Gas');
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		const bar = () => screen.getByRole('region', { name: /ausgewählt|selected/ });
		const box = (title: string) =>
			screen.getByRole('checkbox', {
				name: m.bulk_select_document({ title })
			}) as HTMLInputElement;
		return {
			user,
			bar,
			box,
			confirm: async () => {
				const more = within(bar()).getByRole('button', { name: m.bulk_more() });
				await takeFromMenu(more, m.bulk_confirm());
				await within(bar()).findByRole('progressbar');
			},
			end: async () => {
				await vi.advanceTimersByTimeAsync(POLL);
				await elapseUntil(() => expect(within(bar()).queryByRole('progressbar')).toBeNull());
			}
		};
	}

	it('keeps what is chosen while an action runs, and lets go of what it took', async () => {
		const { user, box, confirm, end } = await acting();
		await user.click(box('Strom'));
		await confirm();
		await user.click(box('Gas'));
		await end();
		expect([box('Strom').checked, box('Gas').checked]).toEqual([false, true]);
	});

	it('reads the list once after an action, its last events and its end together', async () => {
		const send = streamEvents();
		FakeEventSource.last.onopen?.();
		const { user, box, confirm, end } = await acting();
		await user.click(box('Strom'));
		await confirm();
		const lists = () =>
			calls(fetch as ReturnType<typeof fakeApi>).filter((call) =>
				call.startsWith('GET /api/v1/documents?')
			).length;
		const before = lists();
		send('document.updated', { document_id: 'd1' });
		await end();
		expect(lists()).toBe(before);
		await vi.advanceTimersByTimeAsync(5000);
		expect(lists()).toBe(before + 1);
	});

	it('lets go of all after an action on every hit, one taken out of them meanwhile or not', async () => {
		const { user, bar, box, confirm, end } = await acting();
		const chooser = within(bar()).getByRole('button', { name: m.bulk_mode() });
		await takeFromMenu(chooser, m.bulk_select_all({ count: formatNumber(120) }));
		await confirm();
		await user.click(box('Gas'));
		await end();
		expect([box('Strom').checked, box('Gas').checked]).toEqual([false, false]);
	});

	it('keeps what is chosen in another list while an action runs on every hit of the one before', async () => {
		const { user, bar, box, confirm, end } = await acting();
		const chooser = within(bar()).getByRole('button', { name: m.bulk_mode() });
		await takeFromMenu(chooser, m.bulk_select_all({ count: formatNumber(120) }));
		await confirm();
		testPage.url = new URL('http://lekto/ui/documents?contact=c1');
		await elapseUntil(() => expect(box('Strom').checked).toBe(false));
		await user.click(box('Gas'));
		await end();
		expect([box('Strom').checked, box('Gas').checked]).toEqual([false, true]);
	});

	it('chooses the document J went to with X, the focus staying on it', async () => {
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [listedOf({ id: 'd1', title: 'Strom' }), listedOf({ id: 'd2', title: 'Gas' })],
					next_cursor: null
				}),
				'GET /api/v1/documents/count': () => ({ total: 2 })
			})
		);
		render(Page);
		await screen.findByText('Gas');
		(document.activeElement as HTMLElement | null)?.blur();
		await userEvent.keyboard('jjx');
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '1' }) })).toBeTruthy();
		// In the selection mode the item's box stands for its link.
		await waitFor(() => {
			const box = document.activeElement as HTMLInputElement;
			expect(box.closest('[data-list-item]')?.getAttribute('data-list-item')).toBe('d2');
			expect(box.checked).toBe(true);
		});
	});

	it('asks for as many documents to a page as this browser chose for them, and as it chooses', async () => {
		rememberPageSize('documents', 25);
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom', document_date: '2026-10-01' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 120 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText('Strom');
		const listed = () => calls(api).filter((call) => call.startsWith('GET /api/v1/documents?'));
		expect(listed().at(-1)).toContain('limit=25');
		const size = screen.getByRole('button', { name: m.pagination_size({ size: '25' }) });
		await takeFromMenu(size, m.pagination_size({ size: '100' }), 'menuitemradio');
		await waitFor(() => expect(listed().at(-1)).toContain('limit=100'));
		expect(rememberedPageSize('documents')).toBe(100);
	});

	it('stands the documents without headings while sorted by title', async () => {
		testPage.url = new URL('http://lekto/ui/documents?sort=title');
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [listedOf({ id: 'd1', title: 'Strom', document_date: '2026-10-01' })],
					next_cursor: null
				})
			})
		);
		render(Page);
		await screen.findByText('Strom');
		expect(
			screen.queryAllByRole('heading', { level: 2 }).filter((h) => !h.closest('aside'))
		).toEqual([]);
	});

	it('counts the documents of the filters, and asks with each chosen contact', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1&contact=c2&date_from=2026-01-01');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom', document_date: '2026-10-01' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/facets': () => ({
				total: 7,
				contacts: [],
				document_types: [],
				contact_groups: [],
				document_type_groups: [],
				topics: [],
				tags: [],
				years: [],
				undated: 0
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByText(m.documents_total({ count: '7' }))).toBeTruthy();
		for (const path of ['/api/v1/documents?', '/api/v1/documents/facets?']) {
			const call = calls(api).find((entry) => entry.startsWith(`GET ${path}`))!;
			expect(call).toContain('contact_id=c1&contact_id=c2');
			expect(call).toContain('document_date_from=2026-01-01');
		}
	});

	it('spans the axis of the period over the whole archive, whatever is chosen', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1');
		fixedDate('2026-10-15T10:00:00Z');
		const now = 2026;
		const api = archiveApi({
			// The choice holds documents of this year; the archive goes back five years.
			'GET /api/v1/documents/facets': (_, url) => ({
				...NO_FACETS,
				total: 1,
				years: url.searchParams.has('contact_id') ? yearsOf(now) : yearsOf(now, now - 5)
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const axis = await screen.findByRole('group', { name: m.facet_years() });
		await waitFor(() => expect(axis.querySelectorAll('button[data-year]')).toHaveLength(6));
		// Asked without a filter, as far as the scope reaches.
		expect(calls(api)).toContain('GET /api/v1/documents/facets');
	});

	it('spans the axis over the archive of all users while an admin includes them', async () => {
		signIn('admin', { id: OWNER });
		onTestFinished(() => scope.set(false));
		testPage.url = new URL('http://lekto/ui/documents?contact=c1');
		fixedDate('2026-10-15T10:00:00Z');
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents/facets': (_, url) => {
					// The choice holds documents of this year alone.
					const chosen = url.searchParams.has('contact_id');
					const back = chosen ? 0 : url.searchParams.has('all_users') ? 5 : 3;
					return { ...NO_FACETS, total: 1, years: yearsOf(2026, 2026 - back) };
				}
			})
		);
		render(Page);
		const spans = async (years: number) =>
			waitFor(() => {
				const axis = screen.getByRole('group', { name: m.facet_years() });
				expect(axis.querySelectorAll('button[data-year]')).toHaveLength(years);
			});
		await spans(4);
		scope.set(true);
		await spans(6);
		scope.set(false);
		await spans(4);
	});

	it('keeps title and close of the filter sheet at the top, reset and show at the bottom', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
			'GET /api/v1/documents/facets': () => ({
				total: 3,
				contacts: [],
				document_types: [],
				contact_groups: [],
				document_type_groups: [],
				topics: [],
				tags: [],
				years: [],
				undated: 0
			})
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText(m.documents_total({ count: '3' }));
		await user.click(screen.getByRole('button', { name: m.filters_open() }));
		const sheet = await screen.findByRole('dialog', { name: m.filters_title() });
		const close = within(sheet).getAllByRole('button', { name: m.close() });
		expect(close).toHaveLength(1);
		const show = within(sheet).getByRole('button', { name: m.filters_show({ count: '3' }) });
		expect(within(sheet).getByRole('button', { name: m.filters_reset() })).toBeTruthy();
		await user.click(show);
		await left(sheet);
	});

	it('opens a lens: its name as title, its sort by a field asked of the API', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1&sort=field&sort_field=f1');
		const lens = (id: string, name: string) => lensOf({ id, name });
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
			'GET /api/v1/lenses': () => [lens('l1', 'Zu bezahlen'), lens('l2', 'Steuer')]
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByRole('heading', { level: 1, name: 'Zu bezahlen' })).toBeTruthy();
		const listed = calls(api).filter((call) => call.startsWith('GET /api/v1/documents?'));
		expect(listed.at(-1)).toContain('sort=field');
		expect(listed.at(-1)).toContain('sort_field_id=f1');
		// Each lens is a link that opens it (beside the list and, on a phone, as a chip).
		const tax = screen.getAllByRole('link', { name: 'Steuer' });
		expect(tax.map((link) => link.getAttribute('href'))).toEqual(['?lens=l2', '?lens=l2']);
		const open = screen.getAllByRole('link', { name: 'Zu bezahlen' });
		expect(open.every((link) => link.getAttribute('aria-current') === 'page')).toBe(true);
		const all = screen.getAllByRole('link', { name: m.lens_all() });
		expect(all[0].getAttribute('href')).toBe('/ui/documents');
	});

	it('learns from its lenses what their facts name, without asking for it', async () => {
		const fact = { kind: 'iban' as const, ref: 'r1', value: 'DE89 3704 0044 0532 0130 00' };
		testPage.url = new URL('http://lekto/ui/documents');
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
				'GET /api/v1/lenses': () => [lensOf({ name: 'Bank', filter: { facts: [fact] } })]
			})
		);
		render(Page);
		await screen.findAllByRole('link', { name: 'Bank' });
		expect(refValue('iban', 'r1')).toBe(fact.value);
	});

	it('takes a deleted lens out at once and leaves it, before the lenses load again', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		const user = userEvent.setup();
		const api = archiveApi({
			'GET /api/v1/lenses': () => [
				lensOf({ id: 'l1', name: 'Zu bezahlen' }),
				lensOf({ id: 'l2', name: 'Steuer' })
			],
			'DELETE /api/v1/lenses/l1': () => noContent()
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await user.click((await screen.findAllByRole('button', { name: m.lens_edit() }))[0]);
		await user.click(
			await screen.findByRole('button', { name: m.lens_delete({ name: 'Zu bezahlen' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		vi.mocked(goto).mockClear();
		holdReads(api);
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await left('dialog');
		expect(screen.queryAllByRole('link', { name: 'Zu bezahlen' })).toEqual([]);
		expect(screen.getAllByRole('link', { name: 'Steuer' }).length).toBeGreaterThan(0);
		await waitFor(() => expect(goto).toHaveBeenCalled());
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('heading', { level: 1 }))
		);
	});

	it('keeps the lenses of the newest load when an earlier answer comes last', async () => {
		const user = userEvent.setup();
		const [first, second] = [
			lensOf({ id: 'l1', name: 'Zu bezahlen' }),
			lensOf({ id: 'l2', name: 'Steuer' })
		];
		const reads = held();
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/lenses': reads.route,
				'DELETE /api/v1/lenses/l1': () => noContent(),
				'DELETE /api/v1/lenses/l2': () => noContent()
			})
		);
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		render(Page);
		await waitFor(() => expect(reads.asked).toBe(1));
		reads.answer([first, second]);
		for (const { id, name } of [first, second]) {
			testPage.url = new URL(`http://lekto/ui/documents?lens=${id}`);
			await screen.findByRole('heading', { level: 1, name });
			await user.click((await screen.findAllByRole('button', { name: m.lens_edit() }))[0]);
			await user.click(await screen.findByRole('button', { name: m.lens_delete({ name }) }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await left('alertdialog');
			await left('dialog');
		}
		await waitFor(() => expect(reads.asked).toBe(3));
		reads.answer([], 2);
		reads.answer([second], 1); // read before the second was deleted
		await answered();
		expect(screen.queryAllByRole('link', { name: 'Steuer' })).toEqual([]);
	});

	it('shows how many documents each lens, all documents and the trash show', async () => {
		testPage.url = new URL('http://lekto/ui/documents');
		const lens = (id: string, name: string, query: string | null = null) =>
			lensOf({ id, name, query, filter: id === 'l1' ? { tag_ids: ['t1'] } : {} });
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
			'GET /api/v1/lenses': () => [lens('l1', 'Zu bezahlen'), lens('l2', 'Strom', 'strom')],
			'GET /api/v1/documents/count': (_request, url) => ({
				total: url.searchParams.has('tag_id') ? 7 : 1234
			}),
			'GET /api/v1/documents/trash/count': () => ({ total: 3 }),
			'POST /api/v1/documents/search': () => searchPageOf([], { estimated_total: 12 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		// Beside the list (the phone's chips show no numbers).
		const texts = (name: RegExp) =>
			screen.getAllByRole('link', { name }).map((link) => link.textContent ?? '');
		await waitFor(() => expect(texts(/Zu bezahlen/).some((text) => text.includes('7'))).toBe(true));
		expect(texts(/Strom/).some((text) => text.includes('12'))).toBe(true);
		const all = new RegExp(m.lens_all());
		expect(texts(all).some((text) => text.includes(formatNumber(1234)))).toBe(true);
		// The trash right after all documents, with its number in the chips too.
		const trash = screen.getAllByRole('link', { name: new RegExp(m.trash_title()) });
		expect(trash.map((link) => link.getAttribute('href'))).toEqual([
			'/ui/documents/trash',
			'/ui/documents/trash'
		]);
		expect(trash.every((link) => link.textContent?.includes('3'))).toBe(true);
		// A lens with words counts by the words alone, without the embedding.
		const searched = calls(api).find((call) => call.startsWith('POST /api/v1/documents/search?'));
		expect(searched).toContain('semantic_ratio=0');
	});

	it('groups a lens by its deadline and shows its fields on the cards', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		fixedDate('2026-10-15T10:00:00Z');
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [
						listedOf({
							id: 'd1',
							title: 'Strom',
							fields: { f1: '2026-10-14', f2: { amount: '89.00', currency: 'EUR' } }
						}),
						listedOf({ id: 'd2', title: 'Brief' })
					],
					next_cursor: null
				}),
				'GET /api/v1/fields': () => [
					fieldOf({ id: 'f1', name: 'Fällig am', data_type: 'date' }),
					fieldOf({ id: 'f2', name: 'Betrag', data_type: 'amount' })
				],
				'GET /api/v1/lenses': () => [
					lensOf({ grouping: 'due', card_field_ids: ['f2', 'f1'], due_field_id: 'f1' })
				],
				'GET /api/v1/documents/sums': (request) => {
					expect(new URL(request.url).searchParams.getAll('sum_field_id')).toStrictEqual(['f2']);
					return {
						sums: [{ field_id: 'f2', currency: 'EUR', total: '1204.80', documents: 4 }]
					};
				}
			})
		);
		render(Page);
		const overdue = await screen.findByRole('region', { name: m.lens_group_overdue() });
		expect(within(overdue).getByText('Strom')).toBeTruthy();
		expect(within(overdue).getByText(m.due_overdue_one(), { exact: false })).toBeTruthy();
		// On the card, and as the sum of the group in its title.
		expect(within(overdue).getAllByText(formatMoney('89.00', 'EUR'))).toHaveLength(2);
		// The head adds up all hits of the lens.
		expect(await screen.findByText(formatMoney('1204.80', 'EUR'))).toBeTruthy();
		const none = screen.getByRole('region', { name: m.lens_group_no_due() });
		expect(within(none).getByText('Brief')).toBeTruthy();
	});

	it('counts a deadline from the server’s day, and goes on with it at midnight', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		vi.stubEnv('TZ', FAR_EAST); // there the 25th has begun
		fakeTime();
		vi.setSystemTime(new Date('2026-12-24T22:50:00Z')); // ten to midnight on the server
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom', fields: { f1: '2026-12-24' } })],
				next_cursor: null
			}),
			'GET /api/v1/fields': () => [fieldOf({ id: 'f1', name: 'Fällig am', data_type: 'date' })],
			'GET /api/v1/lenses': () => [lensOf({ grouping: 'due', due_field_id: 'f1' })]
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const groupOf = (name: string) =>
			elapseUntil(() => within(screen.getByRole('region', { name })).getByText('Strom'));
		const soon = m.lens_group_soon({ days: formatNumber(DUE_SOON_DAYS) });
		await groupOf(soon);
		await elapse(9 * 60_000);
		await groupOf(soon);
		const asked = calls(api).length;
		await elapse(2 * 60_000);
		await groupOf(m.lens_group_overdue());
		expect(calls(api)).toHaveLength(asked);
	});

	it('asks the sums of a lens with its filter, and names the summed fields apart', async () => {
		// A lens's link carries its filters, as the page writes them (`writeFilters`).
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&field=f1');
		const urls: { facets?: URL; sums?: URL } = {};
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/fields': () => [
					fieldOf({ id: 'f1', name: 'Fällig am', data_type: 'date' }),
					fieldOf({ id: 'f2', name: 'Betrag', data_type: 'amount' })
				],
				'GET /api/v1/lenses': () => [
					lensOf({ card_field_ids: ['f2'], filter: { field_id: 'f1' } })
				],
				'GET /api/v1/documents/facets': (request) => {
					const url = new URL(request.url);
					if (url.searchParams.has('field_id')) urls.facets = url;
					return NO_FACETS;
				},
				'GET /api/v1/documents/sums': (request) => {
					urls.sums = new URL(request.url);
					return { sums: [] };
				}
			})
		);
		render(Page);
		await waitFor(() => {
			expect(urls.facets).toBeDefined();
			expect(urls.sums).toBeDefined();
		});
		// The lens filters by f1 ...
		expect(urls.facets!.searchParams.getAll('field_id')).toStrictEqual(['f1']);
		// ... and so do its sums, which add up f2.
		for (const [name, value] of urls.facets!.searchParams) {
			expect(urls.sums!.searchParams.getAll(name), name).toContain(value);
		}
		expect(urls.sums!.searchParams.getAll('sum_field_id')).toStrictEqual(['f2']);
	});

	it('asks for the sums of a lens once when it opens', async () => {
		testPage.url = new URL('http://lekto/ui/documents');
		const api = archiveApi({
			'GET /api/v1/fields': () => [fieldOf({ id: 'f2', name: 'Betrag', data_type: 'amount' })],
			'GET /api/v1/lenses': () => [lensOf({ card_field_ids: ['f2'], filter: { tag_ids: ['t1'] } })],
			'GET /api/v1/documents/sums': () => ({
				sums: [{ field_id: 'f2', currency: 'EUR', total: '1204.80', documents: 4 }]
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/lenses'));
		await answered(api);
		const sums = () => calls(api).filter((call) => call.startsWith('GET /api/v1/documents/sums'));
		expect(sums()).toHaveLength(0);

		// The link of a lens changes the filters and the summed fields at once.
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1');
		expect(await screen.findByText(formatMoney('1204.80', 'EUR'))).toBeTruthy();
		await answered(api);
		expect(sums()).toHaveLength(1);
	});

	it('shows a card of the documents in the editor of a lens, from the stream too', async () => {
		rememberLayout('stream');
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/documents': () => ({
					items: [listedOf({ id: 'd1', title: 'Strom' })],
					next_cursor: null
				}),
				'GET /api/v1/documents/count': () => ({ total: 1 }),
				'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }),
				'GET /api/v1/lenses': () => [lensOf({ layout: 'stream' })]
			})
		);
		render(Page);
		await screen.findByText(m.stream_none());
		await userEvent.click((await screen.findAllByRole('button', { name: m.lens_edit() }))[0]);
		const editor = await screen.findByRole('dialog', { name: m.lens_edit() });
		expect(await within(editor).findByText('Strom')).toBeTruthy();
	});

	it('offers to keep in the lens what the page shows beyond it, or to go back', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1&tag=t2');
		const lens = lensOf({ filter: { tag_ids: ['t1'] } });
		const patched: unknown[] = [];
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
			'GET /api/v1/lenses': () => [lens],
			'PATCH /api/v1/lenses/l1': async (request) => {
				const body = await request.json();
				patched.push(body);
				return lensOf({ ...lens, ...body });
			}
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		const keep = await screen.findByRole('button', {
			name: m.lens_save_into({ name: 'Zu bezahlen' })
		});
		expect(screen.getByText(m.lens_changed())).toBeTruthy();
		await user.click(keep);
		await waitFor(() => expect(patched).toHaveLength(1));
		expect(patched[0]).toMatchObject({ filter: { tag_ids: ['t1', 't2'] }, query: null });
		await user.click(screen.getByRole('button', { name: m.lens_discard() }));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?lens=l1&tag=t1', listing());
	});

	describe('leads nobody away from the list they went on to', () => {
		const bills = lensOf({ filter: { tag_ids: ['t1'] } });
		const taxes = lensOf({ id: 'l2', name: 'Steuer', filter: { tag_ids: ['t2'] } });

		/** The page at `search`, `call` answered by the test. */
		async function standing(search: string, call: string) {
			vi.mocked(goto).mockImplementation(fakeGoto);
			onTestFinished(() => void vi.mocked(goto).mockReset());
			const slow = held();
			const api = archiveApi({ 'GET /api/v1/lenses': () => [bills, taxes], [call]: slow.route });
			vi.stubGlobal('fetch', api);
			goTo(`/ui/documents${search}`);
			const view = render(Page);
			await answered(api);
			return { user: userEvent.setup(), slow, view, done: () => answered(api) };
		}
		/** Whom the toast tells what became of it. */
		const told = () => vi.spyOn(toast, 'success').mockImplementation(() => '');

		it('while the lens before was saved', async () => {
			const success = told();
			const { user, slow, done } = await standing('?lens=l1&tag=t3', 'PATCH /api/v1/lenses/l1');
			await user.click(
				screen.getByRole('button', { name: m.lens_save_into({ name: bills.name }) })
			);
			await fakeGoto('?lens=l2&tag=t2');
			slow.answer(lensOf({ ...bills, filter: { tag_ids: ['t3'] } }));
			await done();
			expect(success).toHaveBeenCalledExactlyOnceWith(m.lens_saved({ name: bills.name }));
			expect(testPage.url.search).toBe('?lens=l2&tag=t2');
		});

		it('by a filter in the lens while it was saved', async () => {
			const { user, slow, done } = await standing('?lens=l1&tag=t3', 'PATCH /api/v1/lenses/l1');
			await user.click(
				screen.getByRole('button', { name: m.lens_save_into({ name: bills.name }) })
			);
			await fakeGoto('?lens=l1&tag=t3&tag=t4');
			slow.answer(lensOf({ ...bills, filter: { tag_ids: ['t3'] } }));
			await done();
			expect(testPage.url.search).toBe('?lens=l1&tag=t3&tag=t4');
		});

		it('while the editor saved the lens before', async () => {
			const { user, slow, done } = await standing('?lens=l1&tag=t1', 'PATCH /api/v1/lenses/l1');
			await user.click(screen.getAllByRole('button', { name: m.lens_edit() })[0]);
			const editor = await screen.findByRole('dialog', { name: m.lens_edit() });
			await user.click(within(editor).getByRole('button', { name: m.save() }));
			await waitFor(() => expect(slow.asked).toBe(1));
			await fakeGoto('?lens=l2&tag=t2');
			slow.answer({ ...bills, sort: 'title', layout: 'list' });
			await done();
			expect(testPage.url.search).toBe('?lens=l2&tag=t2');
		});

		it('to another page while a lens was deleted', async () => {
			const { user, slow, view, done } = await standing(
				'?lens=l1&tag=t1',
				'DELETE /api/v1/lenses/l1'
			);
			await user.click(screen.getAllByRole('button', { name: m.lens_edit() })[0]);
			await user.click(await screen.findByRole('button', { name: m.lens_delete(bills) }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
			await waitFor(() => expect(slow.asked).toBe(1));
			view.unmount();
			vi.mocked(goto).mockClear();
			slow.answer(noContent());
			await done();
			expect(goto).not.toHaveBeenCalled();
		});
	});

	it('shows the words of a search in its field, no chip beside it, their count by the title', async () => {
		testPage.url = new URL('http://lekto/ui/documents?tag=t1');
		testPage.state = { words: 'Strom', by: OWNER };
		const bodies: unknown[] = [];
		const api = archiveApi({
			'POST /api/v1/documents/search': async (request) => {
				bodies.push(await request.json());
				return searchPageOf([], { estimated_total: 4 });
			}
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		expect(await screen.findByText(m.search_total({ count: '4' }))).toBeTruthy();
		// The words go in the body, never in an address; the filters stay query parameters.
		expect(bodies).toEqual([{ q: 'Strom' }]);
		const searched = calls(api).find((call) => call.startsWith('POST /api/v1/documents/search'));
		expect(searched).toContain('tag_id=t1');
		expect(searched).not.toContain('Strom');
		// The field holds the words and ends the search; the chips are the filters' alone.
		const filters = screen.getByRole('group', { name: m.filters_active() });
		expect(filters.textContent).not.toContain('Strom');
		await user.click(screen.getAllByRole('button', { name: m.documents_search_clear() })[0]);
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tag=t1', searching(''));
	});

	it.each([
		[4, 1724, () => m.search_total_meaning({ count: '4' })],
		[0, 1724, () => m.search_meaning_only()],
		[1, 1, () => m.search_total({ count: '1' })] // the floor left nothing beside the words
	])('counts what %i words found among %i', async (words, total, text) => {
		testPage.state = { words: 'Urlaubsgeld', by: OWNER };
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'POST /api/v1/documents/search': () =>
					searchPageOf([listedOf({ id: 'd1', title: 'Eins' })], {
						estimated_total: total,
						word_total: words,
						semantic: true,
						mode: 'hybrid'
					})
			})
		);
		render(Page);
		expect(await screen.findByText(text())).toBeTruthy();
		expect(screen.queryByText(m.search_total({ count: formatNumber(1724) }))).toBeNull();
	});

	it('counts at least the hits of the words beside the meaning where the search does not know them all', async () => {
		testPage.url = new URL('http://lekto/ui/documents?in_inbox=false');
		testPage.state = { words: 'Urlaubsgeld', by: OWNER };
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'POST /api/v1/documents/search': () =>
					searchPageOf([listedOf({ id: 'd1', title: 'Eins' })], {
						estimated_total: 10000,
						total_at_least: true,
						word_total: 12,
						next_offset: 1,
						semantic: true,
						mode: 'hybrid'
					})
			})
		);
		render(Page);
		expect(await screen.findByText(m.search_total_meaning_at_least({ count: '12' }))).toBeTruthy();
		expect(screen.queryByText(m.search_total_meaning({ count: '12' }))).toBeNull();
	});

	it.each([
		['the first page', ''],
		['a later page', '&page=2']
	])('says of a search on %s what it left out, and offers no action on all', async (_, page) => {
		testPage.url = new URL(`http://lekto/ui/documents?in_inbox=false${page}`);
		testPage.state = { words: 'Rechnung', by: OWNER };
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/pipeline': () => pipelineOf({ meaning_search: true }),
				'POST /api/v1/documents/search': () =>
					searchPageOf([listedOf({ id: 'd1', title: 'Eins' })], {
						estimated_total: 3500,
						total_at_least: true,
						next_offset: 1,
						reason: TOO_LATE
					})
			})
		);
		const user = userEvent.setup();
		render(Page);
		expect(
			await screen.findByText(m.search_total_at_least({ count: formatNumber(3500) }))
		).toBeTruthy();
		expect(await screen.findByText(tooLate(), { exact: false })).toBeTruthy();
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await user.click(
			screen.getByRole('checkbox', { name: m.bulk_select_document({ title: 'Eins' }) })
		);
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '1' }) });
		expect(bar.textContent).toContain(m.bulk_search_too_wide());
		await openMenu(within(bar).getByRole('button', { name: m.bulk_mode() }));
		await screen.findByRole('menuitem', { name: m.bulk_select_page() });
		// Whatever the page would offer all of: the hits the search answered, or the most it takes.
		for (const count of [3500, 1000])
			expect(
				screen.queryByRole('menuitem', { name: m.bulk_select_all({ count: formatNumber(count) }) })
			).toBeNull();
	});

	it('says when a search went by words alone, and offers the meaning once it is ready', async () => {
		testPage.state = { words: 'Weihnachten', by: OWNER };
		let first = true;
		const api = archiveApi({
			'GET /api/v1/pipeline': () => pipelineOf({ meaning_search: true }),
			'POST /api/v1/documents/search': () => {
				const pending = first;
				first = false;
				return searchPageOf([listedOf({ id: 'd1', title: 'Kontoauszug Dezember' })], {
					semantic: !pending,
					mode: pending ? 'words' : 'hybrid',
					reason: pending ? TOO_LATE : null,
					meaning_pending: pending
				});
			}
		});
		vi.stubGlobal('fetch', api);
		events.useFactory((url) => new FakeEventSource(url) as unknown as EventSource);
		events.start(() => {});
		const user = userEvent.setup();
		render(Page);
		expect(await screen.findByText(tooLate(), { exact: false })).toBeTruthy();
		expect(screen.getByText(m.search_meaning_pending(), { exact: false })).toBeTruthy();
		FakeEventSource.last.send('search.meaning_ready', { query: 'Weihnachten' });
		await user.click(await screen.findByRole('button', { name: m.search_with_meaning() }));
		await waitFor(() => expect(screen.queryByText(tooLate(), { exact: false })).toBeNull());
		const searches = calls(api).filter((call) => call.startsWith('POST /api/v1/documents/search'));
		expect(searches[0]).not.toContain('semantic_ratio');
		expect(searches.at(-1)).not.toContain('semantic_ratio');
	});

	it('searches with the meaning from the first page on, not on the page it stands on', async () => {
		vi.mocked(goto).mockImplementation(fakeGoto);
		onTestFinished(() => void vi.mocked(goto).mockReset());
		testPage.state = { words: 'Weihnachten', by: OWNER };
		let words = true;
		const api = archiveApi({
			'GET /api/v1/pipeline': () => pipelineOf({ meaning_search: true }),
			'POST /api/v1/documents/search': (_: Request, url: URL) => {
				const title = `${words ? 'Worte' : 'Bedeutung'} ab ${url.searchParams.get('offset')}`;
				return searchPageOf([listedOf({ id: 'd1', title })], {
					estimated_total: 120,
					semantic: !words,
					mode: words ? 'words' : 'hybrid',
					reason: words ? TOO_LATE : null,
					meaning_pending: words
				});
			}
		});
		vi.stubGlobal('fetch', api);
		const send = streamEvents();
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Worte ab 0');
		await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
		await screen.findByText('Worte ab 50');
		send('search.meaning_ready', { query: 'Weihnachten' });
		words = false;
		const from = calls(api).length;
		await user.click(await screen.findByRole('button', { name: m.search_with_meaning() }));
		expect(await screen.findByText('Bedeutung ab 0')).toBeTruthy();
		await answered();
		expect(testPage.url.search).toBe('');
		expect(
			calls(api)
				.slice(from)
				.filter((call) => call.startsWith('POST /api/v1/documents/search'))
		).toHaveLength(1);
	});

	it('shows nothing of the meaning where the installation has no search by it', async () => {
		testPage.state = { words: 'Strom', by: OWNER };
		const api = archiveApi({
			'POST /api/v1/documents/search': () =>
				searchPageOf([], { reason: reasonOf('search_no_embeddings') })
		});
		vi.stubGlobal('fetch', api);
		fakeTime(); // the pause after typing passes at once
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		render(Page);
		expect(await elapseUntil(() => screen.getByText(m.search_none()))).toBeTruthy();
		const [field] = screen.getAllByRole('searchbox', { name: m.documents_search_label() });
		await user.type(field, 'x');
		await elapse(1000);
		expect(screen.queryByText(m.reason_search_no_embeddings(), { exact: false })).toBeNull();
		expect(calls(api).some((call) => call.includes('/search/warm'))).toBe(false);
	});

	it.each([
		['', 'no page'],
		['?page=3', 'a page of the list without them']
	])(
		'applies the filters this browser last set when opened without any (%s: %s)',
		async (search) => {
			rememberFilters({ ...NO_FILTERS, contacts: ['c1'], tags: ['t1'] }, OWNER);
			vi.mocked(goto).mockImplementation(fakeGoto);
			onTestFinished(() => void vi.mocked(goto).mockReset());
			goTo(`/ui/documents${search}`);
			vi.stubGlobal('fetch', archiveApi());
			render(Page);
			arrive();
			expect(vi.mocked(goto)).toHaveBeenCalledWith(
				'?contact=c1&tag=t1',
				listing({ replace: true, reset: false })
			);
			await waitFor(() => expect(testPage.url.search).toBe('?contact=c1&tag=t1'));
			arrive();
			await answered();
			expect(goto).toHaveBeenCalledOnce();
			// The list a link leads to next keeps its sort in its entry again.
			await fakeGoto('?tag=t2');
			arrive();
			await answered();
			expect(testPage.state.sort).toBe('-document_date');
		}
	);

	it.each<[string, () => void]>([
		[
			'the back button',
			() => {
				navigating.type = 'popstate';
				onTestFinished(() => void (navigating.type = null));
			}
		],
		[
			'the way back of a document',
			() => (testPage.state = { words: '', place: { y: 0 }, by: OWNER })
		]
	])('shows the whole list one comes back to as it was, by %s', async (_, comeBack) => {
		rememberFilters({ ...NO_FILTERS, contacts: ['c1'] }, OWNER);
		comeBack();
		const api = archiveApi();
		vi.stubGlobal('fetch', api);
		render(Page);
		await waitFor(() => expect(pathsOf(calls(api))).toContain('GET /api/v1/documents'));
		expect(vi.mocked(goto).mock.calls.some(([url]) => String(url).includes('contact'))).toBe(false);
		// The next opening finds them again.
		expect(rememberedFilters(OWNER)).toEqual({ ...NO_FILTERS, contacts: ['c1'] });
	});

	it('opens with a fact of a link whose kind is what every object has', async () => {
		testPage.url = new URL('http://lekto/ui/documents?fact=__proto__%3AvalueOf');
		vi.stubGlobal('fetch', archiveApi());
		render(Page);
		await screen.findByRole('heading', { level: 1 });
		expect((await screen.findAllByText(/__proto__/)).length).toBeGreaterThan(0);
	});

	it('shows none of the words another user searched for in this browser', async () => {
		testPage.state = { words: 'Strom', by: 'the-one-before' };
		const fetchMock = archiveApi();
		vi.stubGlobal('fetch', fetchMock);
		render(Page);
		await screen.findByRole('heading', { level: 1 });
		await waitFor(() => expect(calls(fetchMock).length).toBeGreaterThan(0));
		expect(calls(fetchMock).some((call) => call.includes('/documents/search'))).toBe(false);
	});

	it.each([
		// A link's filters show, and are remembered in turn; words and a lens leave the memory.
		['?tag=t2', {}, { ...NO_FILTERS, tags: ['t2'] }],
		['?contact=c2&layout=stream', {}, { ...NO_FILTERS, contacts: ['c2'] }],
		['', { words: 'Strom', by: OWNER }, { ...NO_FILTERS, contacts: ['c1'] }],
		['?lens=l1', {}, { ...NO_FILTERS, contacts: ['c1'] }],
		['?lens=l1&tag=t2', {}, { ...NO_FILTERS, contacts: ['c1'] }]
	])('leaves what a link brings alone (%s %o)', async (search, entry, remembered) => {
		rememberFilters({ ...NO_FILTERS, contacts: ['c1'] }, OWNER);
		testPage.url = new URL(`http://lekto/ui/documents${search}`);
		testPage.state = entry;
		vi.stubGlobal(
			'fetch',
			archiveApi({ 'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }) })
		);
		render(Page);
		await screen.findByRole('heading', { level: 1 });
		expect(vi.mocked(goto)).not.toHaveBeenCalled();
		expect(rememberedFilters(OWNER)).toEqual(remembered);
	});

	it('names the conditions in no address, only by their reference', async () => {
		// Values a person typed: a sender and a word of the subject.
		const sender = filterConditionOf('mail_sender', 'contains', 'kasse@example.test');
		const subject = filterConditionOf('mail_subject', 'contains', 'Mahnung');
		testPage.url = new URL('http://lekto/ui/documents?conditions=r1');
		const api = archiveApi({
			'GET /api/v1/documents/conditions/r1': () => ({
				ref: 'r1',
				conditions: { all: [sender, subject], not: false }
			}),
			'POST /api/v1/documents/conditions': async (request) => {
				const { conditions } = (await request.json()) as { conditions: unknown };
				return { ref: 'r2', conditions };
			}
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		const conditions = await screen.findByRole('group', { name: m.facet_conditions() });
		const chip = await within(conditions).findByRole('button', {
			name: new RegExp(`Mahnung`)
		});
		await user.click(chip);
		await waitFor(() =>
			expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?conditions=r2', listing())
		);
		const requests = calls(api);
		expect(requests).toContain('POST /api/v1/documents/conditions');
		expect(requests.some((call) => call.includes('conditions=r1'))).toBe(true);
		for (const call of [...requests, ...vi.mocked(goto).mock.calls.map(([url]) => String(url))]) {
			expect(call).not.toMatch(/kasse|example\.test|Mahnung/);
		}
	});

	it('remembers the filters as they change, and forgets them with a reset', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1&tag=t1');
		vi.stubGlobal('fetch', archiveApi());
		const user = userEvent.setup();
		render(Page);
		// Above the list; the bar beside it shows the chip too.
		await user.click(
			within(await screen.findByRole('group', { name: m.filters_active() })).getByRole('button', {
				name: m.filter_tag_remove({ name: 't1' })
			})
		);
		expect(rememberedFilters(OWNER)).toEqual({ ...NO_FILTERS, contacts: ['c1'] });
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?contact=c1', listing());
		await user.click(screen.getByRole('button', { name: m.filter_reset() }));
		expect(rememberedFilters(OWNER)).toBeNull();
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('/ui/documents', listing());
	});

	it('does not remember the filters of a lens', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1');
		vi.stubGlobal('fetch', archiveApi());
		const user = userEvent.setup();
		render(Page);
		// Above the list; the bar beside it shows the chip too.
		await user.click(
			within(await screen.findByRole('group', { name: m.filters_active() })).getByRole('button', {
				name: m.filter_tag_remove({ name: 't1' })
			})
		);
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?lens=l1', listing());
		expect(rememberedFilters(OWNER)).toBeNull();
	});

	it('collapses the filters beside the list, counts the active ones, and remembers it', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1&tag=t1');
		vi.stubGlobal('fetch', archiveApi());
		const user = userEvent.setup();
		render(Page);
		const aside = screen.getByRole('complementary', { name: m.filters_title() });
		const collapse = screen.getByRole('button', { name: m.filters_collapse() });
		expect(collapse.getAttribute('aria-expanded')).toBe('true');
		expect(collapse.getAttribute('aria-controls')).toBe(aside.id);
		await user.click(collapse);
		expect(screen.queryByRole('complementary', { name: m.filters_title() })).toBeNull();
		const expand = screen.getByRole('button', {
			name: m.filters_expand_active({ count: '2' })
		});
		expect(expand.getAttribute('aria-expanded')).toBe('false');
		expect(expand.hasAttribute('aria-controls')).toBe(false);
		expect(filtersCollapsed()).toBe(true);
		// The active filters stay as chips.
		expect(screen.getByRole('group', { name: m.filters_active() })).toBeTruthy();
		await user.click(expand);
		expect(screen.getByRole('complementary', { name: m.filters_title() })).toBeTruthy();
		expect(filtersCollapsed()).toBe(false);
	});

	it('has its tools after the title and the search in the document, for Tab and readers', async () => {
		vi.stubGlobal('fetch', archiveApi());
		render(Page);
		const title = await screen.findByRole('heading', { level: 1 });
		const follows = (element: Element) =>
			Boolean(title.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING);
		// Sort, "Auswählen" and the layout, of the desktop and of the row below it alike.
		const tools = [
			...screen.getAllByRole('button', { name: m.bulk_mode() }),
			...document.querySelectorAll(`[aria-label="${m.layout_label()}"]`)
		];
		expect(tools.length).toBeGreaterThan(1);
		expect(tools.every(follows)).toBe(true);
		// And after the page's search field, which stands beside the title.
		const search = screen.getAllByRole('search')[0];
		expect(
			tools.every((tool) =>
				Boolean(search.compareDocumentPosition(tool) & Node.DOCUMENT_POSITION_FOLLOWING)
			)
		).toBe(true);
	});

	it('opens the collapsed filters with the key F, into their search', async () => {
		rememberFiltersCollapsed(true);
		desktop.override(true);
		try {
			vi.stubGlobal('fetch', archiveApi());
			const user = userEvent.setup();
			render(Page);
			await screen.findByRole('heading', { level: 1 });
			(document.activeElement as HTMLElement | null)?.blur();
			await user.keyboard('f');
			const aside = await screen.findByRole('complementary', { name: m.filters_title() });
			await waitFor(() =>
				expect(document.activeElement).toBe(
					within(aside).getByRole('combobox', { name: m.filter_search() })
				)
			);
			expect(filtersCollapsed()).toBe(false);
		} finally {
			desktop.override(null);
		}
	});

	it('shows the chosen values in the bar beside the list, above it once collapsed', async () => {
		testPage.url = new URL('http://lekto/ui/documents?contact=c1');
		desktop.override(true);
		try {
			vi.stubGlobal(
				'fetch',
				archiveApi({
					'GET /api/v1/contacts': () => [contactOf({ id: 'c1', name: 'Muster Bank' })],
					'GET /api/v1/documents/count': () => ({ total: 12345 }),
					'GET /api/v1/documents/facets': () => ({ ...NO_FACETS, total: 123 })
				})
			);
			const user = userEvent.setup();
			render(Page);
			const aside = screen.getByRole('complementary', { name: m.filters_title() });
			const chip = { name: m.filter_remove({ name: 'Muster Bank' }) };
			await within(aside).findByRole('button', chip);
			// Beside the list the bar shows the value: no chip above the list repeats it.
			expect(screen.getAllByRole('button', chip)).toHaveLength(1);
			expect(screen.queryByRole('group', { name: m.filters_active() })).toBeNull();
			// Its foot counts how many of all the filters leave, and resets them.
			const shown = m.filters_shown_of({ shown: '123', total: formatNumber(12345) });
			expect(await within(aside).findByText(shown)).toBeTruthy();
			const reset = within(aside).getByRole('button', { name: m.filters_reset() });
			expect((reset as HTMLButtonElement).disabled).toBe(false);
			// Collapsed, the chosen values stand above the list.
			await user.click(screen.getByRole('button', { name: m.filters_collapse() }));
			const above = screen.getByRole('group', { name: m.filters_active() });
			expect(within(above).getByRole('button', chip)).toBeTruthy();
			expect(screen.getAllByRole('button', chip)).toHaveLength(1);
		} finally {
			desktop.override(null);
		}
	});

	it('opens with the filters collapsed as remembered', async () => {
		rememberFiltersCollapsed(true);
		vi.stubGlobal('fetch', archiveApi());
		render(Page);
		expect(screen.queryByRole('complementary', { name: m.filters_title() })).toBeNull();
		expect(screen.getByRole('button', { name: m.filters_expand() })).toBeTruthy();
	});

	it('says that a selection from a link found nothing, without the owl and the upload', async () => {
		testPage.url = new URL('http://lekto/ui/documents?ids=9b653410,ab12cd34');
		vi.stubGlobal('fetch', archiveApi());
		render(Page);
		expect(await screen.findByText(m.documents_none_selected())).toBeTruthy();
		expect(screen.queryByText(m.documents_none())).toBeNull();
		expect(screen.queryByRole('link', { name: m.documents_to_inbox() })).toBeNull();
		expect(document.querySelector('[data-mascot]')).toBeNull();
	});

	it('takes no lane from an older link', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lane=yellow');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [], next_cursor: null })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByText(m.documents_none())).toBeTruthy();
		const listed = calls(api).filter((call) => call.startsWith('GET /api/v1/documents'));
		expect(listed.length).toBeGreaterThan(0);
		expect(listed.every((call) => !call.includes('lane'))).toBe(true);
	});
});

describe('the menu of a row', () => {
	/** Strom, which the caller edits, and Gas, which it only reads. */
	function rows() {
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [
					listedOf({ id: 'd1', title: 'Strom' }),
					listedOf({ id: 'd2', title: 'Gas', access: 'read' })
				],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: 2 }),
			'DELETE /api/v1/documents/d1': () => noContent(),
			'POST /api/v1/documents/d1/restore': () => documentOf({ id: 'd1', title: 'Strom' })
		});
		vi.stubGlobal('fetch', api);
		return api;
	}

	async function openRowMenu(title: string) {
		await openMenu(await screen.findByRole('button', { name: m.document_row_menu({ title }) }));
	}

	it('stands at a document its caller edits, not at one it only reads', async () => {
		rows();
		render(Page);
		await screen.findByText('Gas');
		expect(
			screen.getByRole('button', { name: m.document_row_menu({ title: 'Strom' }) })
		).toBeTruthy();
		expect(
			screen.queryByRole('button', { name: m.document_row_menu({ title: 'Gas' }) })
		).toBeNull();
	});

	it('opens the document', async () => {
		rows();
		render(Page);
		await openRowMenu('Strom');
		await userEvent.click(await screen.findByRole('menuitem', { name: m.document_open() }));
		expect(vi.mocked(goto)).toHaveBeenCalledWith(expect.stringMatching(/\/ui\/documents\/d1\b/));
	});

	it('puts the document in the trash, says so with the way back, and counts the lenses anew', async () => {
		const success = vi.spyOn(toast, 'success');
		const api = rows();
		render(Page);
		await openRowMenu('Strom');
		const counted = () =>
			calls(api).filter((call) => call.startsWith('GET /api/v1/documents/trash/count')).length;
		await waitFor(() => expect(counted()).toBeGreaterThan(0));
		const before = counted();
		await userEvent.click(await screen.findByRole('menuitem', { name: m.trash_move() }));
		await waitFor(() => expect(calls(api)).toContain('DELETE /api/v1/documents/d1'));
		expect(success).toHaveBeenCalledWith(
			m.trash_toast_one({ title: quoted('Strom') }),
			expect.objectContaining({ action: expect.objectContaining({ label: m.trash_undo() }) })
		);
		await waitFor(() => expect(counted()).toBeGreaterThan(before));
		success.mockRestore();
	});

	it('asks for nothing when one takes an action back after leaving the page', async () => {
		const said = vi.spyOn(toast, 'success').mockReturnValue('');
		const api = rows();
		const { unmount } = render(Page);
		await openRowMenu('Strom');
		await userEvent.click(screen.getByRole('menuitem', { name: m.trash_move() }));
		await elapseUntil(() => expect(said).toHaveBeenCalled());
		unmount();
		await answered(api);
		const before = calls(api).length;
		fakeTime(); // the wait for a burst passes at once
		const options = said.mock.calls[0][1];
		(options as unknown as { action: { onClick: () => void } }).action.onClick();
		await elapse(1000);
		expect(calls(api).slice(before)).toEqual(['POST /api/v1/documents/d1/restore']);
		said.mockRestore();
	});

	it('reads the list and its numbers once for an action and the event of it', async () => {
		const api = rows();
		const send = streamEvents();
		FakeEventSource.last.onopen?.();
		render(Page);
		await screen.findByText('Strom');
		await answered(api);
		const before = calls(api).length;
		await openRowMenu('Strom');
		fakeTime(); // the wait for a burst passes at once
		await fireEvent.click(screen.getByRole('menuitem', { name: m.trash_move() }));
		await elapseUntil(() => expect(calls(api)).toContain('DELETE /api/v1/documents/d1'));
		send('document.trashed', { document_id: 'd1' });
		await elapse(1000);
		expect(pathsOf(calls(api).slice(before))).toEqual([
			'DELETE /api/v1/documents/d1',
			'GET /api/v1/documents',
			'GET /api/v1/documents/count',
			'GET /api/v1/documents/facets',
			'GET /api/v1/documents/trash/count'
		]);
	});
});

describe('the sums of a lens', () => {
	const EUROS = (total: string, documents = 2) => ({
		sums: [{ field_id: 'f2', currency: 'EUR', total, documents }]
	});
	const LENS_ROUTES = {
		'GET /api/v1/fields': () => [
			fieldOf({ id: 'f2', name: 'Betrag', data_type: 'amount' }),
			fieldOf({
				id: 'f3',
				name: 'Rechnungsbetrag',
				data_type: 'amount',
				document_type_ids: ['invoice']
			})
		],
		'GET /api/v1/lenses': () => [lensOf({ card_field_ids: ['f2'] })]
	};
	const sumRequests = (api: ReturnType<typeof archiveApi>) =>
		calls(api).filter((call) => call.startsWith('GET /api/v1/documents/sums'));
	const choose = async (user: ReturnType<typeof userEvent.setup>, item: string) => {
		const bar = screen.getByRole('region', { name: /ausgewählt|selected/ });
		await takeFromMenu(within(bar).getByRole('button', { name: m.bulk_mode() }), item);
	};

	it('are asked for again when the filters change', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		const api = archiveApi({
			...LENS_ROUTES,
			'GET /api/v1/documents/sums': (_, url) =>
				EUROS(url.searchParams.has('tag_id') ? '10.00' : '1204.80')
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByText(formatMoney('1204.80', 'EUR'))).toBeTruthy();

		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1');
		expect(await screen.findByText(formatMoney('10.00', 'EUR'))).toBeTruthy();
		expect(screen.queryByText(formatMoney('1204.80', 'EUR'))).toBeNull();
	});

	it('show the answer of the newest request, not of the slowest', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		const slow = held();
		const api = archiveApi({
			...LENS_ROUTES,
			'GET /api/v1/documents/sums': (_, url) =>
				url.searchParams.has('tag_id') ? EUROS('10.00') : slow.route()
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await waitFor(() => expect(sumRequests(api)).toHaveLength(1));
		testPage.url = new URL('http://lekto/ui/documents?lens=l1&tag=t1');
		expect(await screen.findByText(formatMoney('10.00', 'EUR'))).toBeTruthy();
		slow.answer(EUROS('1204.80'));
		await answered(api);
		expect(screen.queryByText(formatMoney('1204.80', 'EUR'))).toBeNull();
		expect(screen.getByText(formatMoney('10.00', 'EUR'))).toBeTruthy();
	});

	it('add up the cards chosen by hand in the bar of the selection', async () => {
		testPage.url = new URL('http://lekto/ui/documents?lens=l1');
		const api = archiveApi({
			...LENS_ROUTES,
			'GET /api/v1/documents': () => ({
				items: [
					listedOf({
						id: 'd1',
						title: 'Strom',
						fields: { f2: { amount: '89.00', currency: 'EUR' } }
					}),
					listedOf({ id: 'd2', title: 'Gas', fields: { f2: { amount: '10.50', currency: 'EUR' } } })
				],
				next_cursor: null
			}),
			'GET /api/v1/documents/sums': () => EUROS('1204.80')
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Strom');
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await choose(user, m.bulk_select_page());
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: '2' }) });
		expect(within(bar).getByText(formatMoney('99.50', 'EUR'), { exact: false })).toBeTruthy();
	});

	/** The fields "Feld setzen" offers for all `total` hits of the page at `query`. */
	async function offeredForAll(query: string, total: string) {
		testPage.url = new URL(`http://lekto/ui/documents?${query}`);
		const api = archiveApi({
			...LENS_ROUTES,
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Strom' })],
				next_cursor: null
			}),
			'GET /api/v1/documents/count': () => ({ total: Number(total) }),
			// Whatever the filter chooses of the types, they count all of them.
			'GET /api/v1/documents/facets': () => ({
				...NO_FACETS,
				total: Number(total),
				document_types: [
					{ id: 'invoice', count: 40 },
					{ id: 'payslip', count: 15 }
				]
			}),
			'GET /api/v1/documents/sums': () => EUROS('1204.80')
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Strom');
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await choose(user, m.bulk_select_all({ count: total }));
		const bar = screen.getByRole('region', { name: m.selection_selected({ count: total }) });
		await takeFromMenu(
			within(bar).getByRole('button', { name: m.bulk_more() }),
			m.bulk_set_field()
		);
		return optionsOf(screen.getByLabelText(m.bulk_field()));
	}

	it('name for how many of all hits a field fits, by the types of the facets', async () => {
		const offered = await offeredForAll('lens=l1', '55');
		expect(offered.map((option) => option.value)).toStrictEqual(['f2', 'f3']);
		expect(offered[1].label).toContain(
			m.bulk_field_fits({ type: m.field_def_type_amount(), fit: '40', total: '55' })
		);
	});

	it('offer for all hits no field of a type the filters leave out', async () => {
		const offered = await offeredForAll('lens=l1&not_type=invoice', '15');
		expect(offered.map((option) => option.value)).toStrictEqual(['f2']);
	});
});

describe('what is done to the chosen documents', () => {
	const bar = () => screen.getByRole('region', { name: /ausgewählt|selected/ });
	/** How many the bar says are chosen. */
	const counted = (count: number) =>
		waitFor(() =>
			screen.getByRole('region', { name: m.selection_selected({ count: formatNumber(count) }) })
		);
	const chooser = () => within(bar()).getByRole('button', { name: m.bulk_mode() });
	const more = () => within(bar()).getByRole('button', { name: m.bulk_more() });
	const box = (title: string) =>
		screen.findByRole('checkbox', { name: m.bulk_select_document({ title }) });

	/** The page at `search` in the selection mode, `total` documents in all or found by `words`:
	 * d1 and d2 on its first page, d3 and d4 on its second. */
	async function selecting(search = '', { words = '', total = 120 } = {}) {
		testPage.url = new URL(`http://lekto/ui/documents${search}`);
		testPage.state = words ? { words, by: OWNER } : {};
		const listed = (url: URL) =>
			(url.searchParams.get('offset') === '50' ? ['d3', 'd4'] : ['d1', 'd2']).map((id) =>
				listedOf({ id, title: id })
			);
		const api = archiveApi({
			'GET /api/v1/documents': (_, url) => ({ items: listed(url), next_cursor: null }),
			'GET /api/v1/documents/count': () => ({ total }),
			'POST /api/v1/documents/search': (_, url) =>
				searchPageOf(listed(url), { estimated_total: total }),
			'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }),
			'POST /api/v1/documents/bulk': () => operationOf({ total })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await userEvent.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await box('d1');
		await answered(api);
		return api;
	}

	/** What confirming them asks the API for. */
	async function confirmed(api: ReturnType<typeof archiveApi>) {
		await takeFromMenu(more(), m.bulk_confirm());
		const asked = () => calls(api).filter((call) => call.startsWith('POST /api/v1/documents/bulk'));
		await waitFor(() => expect(asked()).toHaveLength(1));
		const { action, ...chosen } = await sentTo(api, 'POST /api/v1/documents/bulk');
		expect(action).toEqual({ kind: 'confirm' });
		return { query: asked()[0].split('?')[1] ?? '', ...chosen };
	}

	it.each([
		['the list', '', '', { query: '' }],
		['the filters', '?tag=t1', '', { query: 'tag_id=t1' }],
		['a link', '?ids=9b653410,ab12cd34', '', { query: 'ids=9b653410&ids=ab12cd34' }],
		['the words of a search', '', 'Strom', { query: '', q: 'Strom' }],
		['the words and the filters', '?tag=t1', 'Strom', { query: 'tag_id=t1', q: 'Strom' }]
	])(
		'is for every hit of %s once all are chosen, and no other',
		async (_of, search, words, hit) => {
			const api = await selecting(search, { words });
			await takeFromMenu(chooser(), m.bulk_select_all({ count: '120' }));
			await counted(120);
			expect(await confirmed(api)).toEqual({ document_ids: null, ...hit });
		}
	);

	it('is for those of all users while an admin includes them', async () => {
		signIn('admin', { id: OWNER });
		onTestFinished(() => scope.set(false));
		scope.set(true);
		const api = await selecting();
		await takeFromMenu(chooser(), m.bulk_select_all({ count: '120' }));
		await counted(120);
		expect(await confirmed(api)).toEqual({ document_ids: null, query: 'all_users=true' });
	});

	it('leaves out the one taken from every hit, and what the page does not show', async () => {
		const api = await selecting('?tag=t1');
		await takeFromMenu(chooser(), m.bulk_select_all({ count: '120' }));
		await userEvent.click(await box('d2'));
		await counted(1);
		expect(await confirmed(api)).toEqual({ document_ids: ['d1'], query: '' });
	});

	it('is for what was chosen on each page', async () => {
		const api = await selecting();
		await takeFromMenu(chooser(), m.bulk_select_page());
		await counted(2);
		goTo('/ui/documents?page=2');
		await box('d3');
		await counted(2);
		await takeFromMenu(chooser(), m.bulk_select_page());
		await counted(4);
		expect(await confirmed(api)).toEqual({ document_ids: ['d1', 'd2', 'd3', 'd4'], query: '' });
	});

	it('is for no more documents than one action takes, which the bar says', async () => {
		await selecting('', { total: MAX_DOCUMENTS + 1 });
		await userEvent.click(await box('d1'));
		expect(bar().textContent).toContain(m.bulk_limit({ max: formatNumber(MAX_DOCUMENTS) }));
		await openMenu(chooser());
		await screen.findByRole('menuitem', { name: m.bulk_select_page() });
		const count = formatNumber(MAX_DOCUMENTS + 1);
		expect(screen.queryByRole('menuitem', { name: m.bulk_select_all({ count }) })).toBeNull();
	});

	it('is for as many hits as a search reaches, which the bar says', async () => {
		await selecting('', { words: 'Strom', total: MAX_HITS + 500 });
		const count = formatNumber(MAX_HITS);
		await takeFromMenu(chooser(), m.bulk_select_all({ count }));
		await counted(MAX_HITS);
		expect(bar().textContent).toContain(m.bulk_all_hits_capped({ count }));
	});

	it('is offered in the list, not in the stream, whose cards choose nothing', async () => {
		await selecting();
		await userEvent.click(await box('d1'));
		goTo('/ui/documents?layout=stream');
		await waitFor(() => expect(screen.queryByRole('checkbox')).toBeNull());
		expect(screen.queryByRole('region', { name: /ausgewählt|selected/ })).toBeNull();
	});

	it('opens the editor of the pages with them in the order chosen, and lets go once merged', async () => {
		const api = await selecting();
		await userEvent.click(await box('d2'));
		goTo('/ui/documents?page=2');
		await userEvent.click(await box('d3'));
		await counted(2);
		await takeFromMenu(more(), m.bulk_merge());
		await waitFor(() => expect(editor.given?.open).toBe(true));
		expect(editor.given?.document.id).toBe('d2');
		expect(editor.given?.mergeWith.map(({ id }) => id)).toEqual(['d3']);
		const lists = () => calls(api).filter((call) => /^GET \/api\/v1\/documents\?/.test(call));
		const before = lists().length;
		editor.given?.onedited();
		await counted(0);
		await waitFor(() => expect(lists().length).toBeGreaterThan(before));
	});
});

describe('the number of hits', () => {
	const found = (total: number, more: Parameters<typeof searchPageOf>[1] = {}) =>
		searchPageOf([listedOf({ id: 'h1', title: `Fund ${total}` })], {
			estimated_total: total,
			...more
		});
	const told = (total: number) =>
		screen.queryByText(m.search_total({ count: formatNumber(total) }));

	/** The list of 160 documents; what is searched for then waits for the test to answer. */
	async function archive() {
		const search = held();
		vi.stubGlobal(
			'fetch',
			archiveApi({
				'GET /api/v1/pipeline': () => pipelineOf({ meaning_search: true }),
				'GET /api/v1/documents': () => ({
					items: [listedOf({ id: 'd1', title: 'Eins' })],
					next_cursor: null
				}),
				'GET /api/v1/documents/count': () => ({ total: 160 }),
				'POST /api/v1/documents/search': search.route
			})
		);
		render(Page);
		await elapseUntil(() => screen.getByText('Eins'));
		const searchFor = async (words: string) => {
			const asked = search.asked;
			testPage.state = { words, by: OWNER };
			await elapseUntil(() => expect(search.asked).toBe(asked + 1));
		};
		return { search, searchFor };
	}

	it('stands by a search once it is known, never that of the list or the search before', async () => {
		const { search, searchFor } = await archive();
		await searchFor('Strom');
		expect(told(160)).toBeNull();
		search.answer(found(3));
		await waitFor(() => expect(told(3)).toBeTruthy());
		await searchFor('Gas');
		expect(told(3)).toBeNull();
		search.answer(found(0), 1);
		await waitFor(() => expect(told(0)).toBeTruthy());
	});

	it('goes with the reach it was counted for', async () => {
		signIn('admin', { id: OWNER });
		onTestFinished(() => scope.set(false));
		const { search, searchFor } = await archive();
		await searchFor('Strom');
		search.answer(found(3));
		await waitFor(() => expect(told(3)).toBeTruthy());
		scope.set(true);
		await waitFor(() => expect(search.asked).toBe(2));
		expect(told(3)).toBeNull();
	});

	it('is that of the newest search, also where the one before is answered last', async () => {
		const { search, searchFor } = await archive();
		await searchFor('Strom');
		await searchFor('Gas');
		search.answer(found(3, { reason: TOO_LATE, meaning_pending: true }), 1);
		await waitFor(() => expect(told(3)).toBeTruthy());
		search.answer(found(99, { mode: 'hybrid' }));
		await answered();
		expect(told(3)).toBeTruthy();
		// Nor does it take the hint of the newest away.
		expect(screen.getByText(m.search_meaning_pending(), { exact: false })).toBeTruthy();
	});

	it('offers no action on all of them before it is known', async () => {
		const { search, searchFor } = await archive();
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await searchFor('Strom');
		const menu = () =>
			within(screen.getByRole('region', { name: /ausgewählt|selected/ })).getByRole('button', {
				name: m.bulk_mode()
			});
		await openMenu(menu());
		await screen.findByRole('menuitem', { name: m.bulk_select_page() });
		expect(
			screen.queryByRole('menuitem', { name: m.bulk_select_all({ count: '160' }) })
		).toBeNull();
		search.answer(found(12));
		await screen.findByRole('menuitem', { name: m.bulk_select_all({ count: '12' }) });
	});

	it('comes with a word that it takes long, also from the list', async () => {
		fakeTime();
		const { search, searchFor } = await archive();
		await searchFor('Strom');
		expect(screen.queryByText(m.search_slow())).toBeNull();
		await elapse(SLOW_AFTER);
		expect(screen.getByText(m.search_slow())).toBeTruthy();
		search.answer(found(3));
		await elapseUntil(() => expect(told(3)).toBeTruthy());
		expect(screen.queryByText(m.search_slow())).toBeNull();
	});
});

describe('conditions let go shortly after one another', () => {
	/** The documents under three conditions, the first already on its way out: the API seals the
	 * rest once the test answers. The page goes on a moment after it is told to, as in the
	 * browser. */
	async function lettingGo() {
		vi.mocked(goto).mockImplementation(async (...to) => {
			await turn();
			await fakeGoto(...to);
		});
		onTestFinished(() => void vi.mocked(goto).mockReset());
		goTo('/ui/documents?conditions=r0');
		const all = ['Angebot', 'Mahnung', 'Vertrag'].map((value) =>
			filterConditionOf('mail_subject', 'contains', value)
		);
		const seal = held();
		const sealed: unknown[] = [];
		const api = archiveApi({
			'GET /api/v1/documents/conditions/r0': () => ({ ref: 'r0', conditions: { all, not: false } }),
			'POST /api/v1/documents/conditions': async (request: Request) => {
				const { conditions } = (await request.json()) as {
					conditions: { all: { value: string }[] };
				};
				const nth = sealed.push(conditions.all.map(({ value }) => value));
				await seal.route();
				return { ref: `r${nth}`, conditions };
			}
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		const { unmount } = render(Page);
		const letGo = async (value: string) => {
			const above = await screen.findByRole('group', { name: m.filters_active() });
			await user.click(await within(above).findByRole('button', { name: new RegExp(value) }));
		};
		await letGo('Angebot');
		await waitFor(() => expect(seal.asked).toBe(1));
		return { letGo, seal, sealed, unmount };
	}

	it('both go, the second from what the first leaves', async () => {
		const { letGo, seal, sealed } = await lettingGo();
		await letGo('Mahnung');
		seal.answer();
		await waitFor(() => expect(seal.asked).toBe(2));
		seal.answer(undefined, 1);
		await waitFor(() => expect(testPage.url.search).toBe('?conditions=r2'));
		expect(sealed).toEqual([['Mahnung', 'Vertrag'], ['Vertrag']]);
	});

	it('change nothing on the page one has opened meanwhile, nor for the next opening', async () => {
		const { seal, unmount } = await lettingGo();
		unmount();
		goTo('/ui/documents/d1', { id: 'd1' });
		seal.answer();
		await answered();
		expect(testPage.url.href).toBe('http://lekto/ui/documents/d1');
		expect(rememberedFilters(OWNER)?.conditions).toBe('r0');
	});
});

describe('the page in the link', () => {
	/** The documents at `search`, each page of them a row that names it, its tag and its sort,
	 * with or without words; the page goes where it navigates to. `lists` counts what it asked for
	 * rows. */
	async function open(search: string, routes: Routes = {}, entry: App.PageState = {}) {
		vi.mocked(goto).mockImplementation(fakeGoto);
		onTestFinished(() => void vi.mocked(goto).mockReset());
		goTo(`/ui/documents${search}`, {}, entry);
		const row = (url: URL) => {
			const page = Number(url.searchParams.get('offset')) / 50 + 1;
			const shown = ['tag_id', 'sort'].flatMap((name) => url.searchParams.get(name) ?? []);
			return listedOf({ id: `d${page}`, title: [`Seite ${page}`, ...shown].join(', ') });
		};
		const api = archiveApi({
			'GET /api/v1/documents': (_: Request, url: URL) => ({ items: [row(url)], next_cursor: null }),
			'GET /api/v1/documents/count': () => ({ total: 200 }),
			'POST /api/v1/documents/search': (_: Request, url: URL) =>
				searchPageOf([row(url)], { estimated_total: 200 }),
			...routes
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		arrive();
		const lists = () =>
			calls(api).filter((call) => /documents(\/search)?\?.*offset=/.test(call)).length;
		return { user, lists };
	}

	type User = Awaited<ReturnType<typeof open>>['user'];
	const sortByTitle = (before = m.sort_document_date_desc()) =>
		takeFromMenu(
			screen.getAllByRole('button', { name: m.sort_current({ label: before }) })[0],
			m.sort_title_asc(),
			'menuitemradio'
		);

	it.each([
		[
			'a filter',
			'?contact=c1&tag=t1&page=3',
			['?contact=c1', 'Seite 1, -document_date'],
			async (user: User) =>
				user.click(
					within(screen.getByRole('group', { name: m.filters_active() })).getByRole('button', {
						name: m.filter_tag_remove({ name: 't1' })
					})
				)
		],
		['the sort', '?page=3', ['?sort=title', 'Seite 1, title'], async () => sortByTitle()],
		[
			'the words',
			'?page=3',
			['', 'Seite 1, relevance'],
			async (user: User) =>
				user.type(
					screen.getAllByRole('searchbox', { name: m.documents_search_label() })[0],
					'Strom{Enter}'
				)
		],
		[
			'the end of a selection by link',
			'?ids=9b653410&page=3',
			['', 'Seite 1, -document_date'],
			async (user: User) =>
				user.click(screen.getByRole('button', { name: m.selection_chip_remove() }))
		]
	])(
		'starts at the first for another list, and goes back to the one left (%s)',
		async (_, ...rest) => {
			const [from, [to, row], change] = rest;
			const { user, lists } = await open(from);
			await screen.findByText(/^Seite 3.*, -document_date$/);
			await change(user);
			expect(await screen.findByText(row)).toBeTruthy();
			expect(testPage.url.search).toBe(to);
			expect(lists()).toBe(2);
			fakeBack();
			expect(await screen.findByText(/^Seite 3.*, -document_date$/)).toBeTruthy();
			await answered();
			expect(testPage.url.searchParams.get('page')).toBe('3');
			expect(lists()).toBe(3);
		}
	);

	it('goes back to every list in the sort it had, however one sorted since', async () => {
		const { lists } = await open('?tag=t1&page=3');
		await screen.findByText('Seite 3, t1, -document_date');
		await fakeGoto('?tag=t2');
		arrive();
		await screen.findByText('Seite 1, t2, -document_date');
		await sortByTitle();
		await screen.findByText('Seite 1, t2, title');
		fakeBack();
		expect(await screen.findByText('Seite 1, t2, -document_date')).toBeTruthy();
		fakeBack();
		expect(await screen.findByText('Seite 3, t1, -document_date')).toBeTruthy();
		await answered();
		expect(testPage.url.search).toBe('?tag=t1&page=3');
		expect(lists()).toBe(5);
	});

	it('goes on from a list one came back to in the sort it has there', async () => {
		const { user } = await open('?tag=t1');
		await screen.findByText('Seite 1, t1, -document_date');
		await sortByTitle();
		await screen.findByText('Seite 1, t1, title');
		await user.keyboard('{Escape}'); // the choice leaves its menu open
		await left('menu');
		fakeBack();
		await screen.findByText('Seite 1, t1, -document_date');
		await answered();
		await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
		expect(await screen.findByText('Seite 2, t1, -document_date')).toBeTruthy();
		const chips = within(screen.getByRole('group', { name: m.filters_active() }));
		await user.click(chips.getByRole('button', { name: m.filter_tag_remove({ name: 't1' }) }));
		expect(await screen.findByText('Seite 1, -document_date')).toBeTruthy();
		expect(returnTo.list?.sort).toBe('-document_date');
		// Opened anew, the list stands in the sort chosen last.
		await fakeGoto('/ui/documents');
		arrive();
		expect(await screen.findByText('Seite 1, title')).toBeTruthy();
	});

	it('goes on from a search one came back to in the sort it has there', async () => {
		const { user } = await open('', {}, { words: 'Strom', by: OWNER });
		await screen.findByText('Seite 1, relevance');
		await sortByTitle(m.sort_relevance());
		await screen.findByText('Seite 1, title');
		await user.keyboard('{Escape}'); // the choice leaves its menu open
		await left('menu');
		fakeBack();
		await screen.findByText('Seite 1, relevance');
		await user.click(screen.getByRole('button', { name: m.pagination_page({ page: '2' }) }));
		expect(await screen.findByText('Seite 2, relevance')).toBeTruthy();
	});

	it('writes no sort into the history entry of a link that names one', async () => {
		await open('?sort=title');
		await screen.findByText('Seite 1, title');
		await answered();
		expect(testPage.state.sort).toBeUndefined();
	});

	it('leaves a lens without a sort of its own as it was, once one goes back to it', async () => {
		await open('?lens=l1&tag=t1', {
			'GET /api/v1/lenses': () => [lensOf({ layout: 'list', filter: { tag_ids: ['t1'] } })]
		});
		await screen.findByText('Seite 1, t1, -document_date');
		await sortByTitle();
		await screen.findByText('Seite 1, t1, title');
		expect(screen.getByText(m.lens_changed())).toBeTruthy();
		fakeBack();
		await screen.findByText('Seite 1, t1, -document_date');
		await answered();
		expect(testPage.url.search).toBe('?lens=l1&tag=t1');
		expect(screen.queryByText(m.lens_changed())).toBeNull();
	});

	it.each<[string, App.PageState]>([
		['a bookmark', {}],
		['a reload or the back button', { hitsSort: 'relevance', by: OWNER }],
		['the way back to it before it had words', { sort: '-document_date', by: OWNER }]
	])('sorts the hits of a lens by relevance, opened by %s', async (_, entry) => {
		const lens = lensOf({ layout: 'list', query: 'Strom' });
		await open('?lens=l1', { 'GET /api/v1/lenses': () => [lens] }, entry);
		await screen.findByText('Seite 1, relevance');
		await answered();
		expect(testPage.state.hitsSort).toBe('relevance');
		await sortByTitle(m.sort_relevance());
		await screen.findByText('Seite 1, title');
		fakeBack();
		expect(await screen.findByText('Seite 1, relevance')).toBeTruthy();
	});

	it('lists a lens in the sort it had without words once it has lost them', async () => {
		const entry = { sort: 'title', hitsSort: '-created_at', by: OWNER };
		await open('?lens=l1', { 'GET /api/v1/lenses': () => [lensOf({ layout: 'list' })] }, entry);
		await answered();
		expect(await screen.findByText('Seite 1, title')).toBeTruthy();
	});

	it.each([
		['is not there any more', () => []],
		['cannot be read', () => problem(500)]
	])('goes back to a list in the sort it had where its lens %s', async (_, lenses) => {
		await open('?lens=l1', { 'GET /api/v1/lenses': lenses });
		await screen.findByText('Seite 1, -document_date');
		await sortByTitle();
		await screen.findByText('Seite 1, title');
		fakeBack();
		expect(await screen.findByText('Seite 1, -document_date')).toBeTruthy();
	});

	it('cuts nobody off who goes on before the lenses are read', async () => {
		const slow = held();
		await open('?lens=l1', { 'GET /api/v1/lenses': slow.route });
		await waitFor(() => expect(slow.asked).toBe(1));
		navigating.to = { url: new URL('http://lekto/ui/documents/d1') };
		onTestFinished(() => void (navigating.to = null));
		vi.mocked(goto).mockClear();
		slow.answer([lensOf({ layout: 'list', query: 'Strom' })]);
		expect(await screen.findByText('Seite 1, relevance')).toBeTruthy();
		await answered();
		expect(goto).not.toHaveBeenCalled();
	});

	it('keeps the words of a lens that is not read yet when one filters or sorts', async () => {
		const slow = held();
		const lens = lensOf({ layout: 'list', query: 'Strom', filter: { tag_ids: ['t1', 't2'] } });
		const { user, lists } = await open('?lens=l1&tag=t1&tag=t2', {
			'GET /api/v1/lenses': slow.route
		});
		const chips = await screen.findByRole('group', { name: m.filters_active() });
		await user.click(
			within(chips).getByRole('button', { name: m.filter_tag_remove({ name: 't2' }) })
		);
		await waitFor(() => expect(testPage.url.search).toBe('?lens=l1&tag=t1'));
		expect(testPage.state.words).toBeUndefined();
		await sortByTitle();
		await waitFor(() => expect(testPage.url.search).toContain('sort=title'));
		expect(lists()).toBe(0);
		slow.answer([lens]);
		expect(await screen.findByText('Seite 1, t1, title')).toBeTruthy();
		expect(screen.getAllByDisplayValue('Strom').length).toBeGreaterThan(0);
		await answered();
		expect(lists()).toBe(1);
	});

	it('goes for the first when an admin switches the reach, in the same history entry', async () => {
		signIn('admin', { id: OWNER });
		onTestFinished(() => scope.set(false));
		const { lists } = await open('?tag=t1&page=3');
		await screen.findByText(/^Seite 3/);
		scope.set(true);
		expect(await screen.findByText(/^Seite 1/)).toBeTruthy();
		await answered();
		expect(testPage.url.search).toBe('?tag=t1');
		expect(vi.mocked(goto).mock.lastCall?.[1]?.replace).toBe(true);
		expect(lists()).toBe(2);
	});

	it('stays when the layout of a link gives way to another, and so does the choice', async () => {
		const { user, lists } = await open('?layout=list&page=3');
		rememberSort('title', false); // chosen meanwhile, in another tab
		const title = 'Seite 3, -document_date';
		await screen.findByText(title);
		await user.click(screen.getAllByRole('button', { name: m.bulk_mode() })[0]);
		await user.click(screen.getByRole('checkbox', { name: m.bulk_select_document({ title }) }));
		await user.click(screen.getAllByRole('button', { name: m.layout_grid() })[0]);
		await answered();
		expect(testPage.url.search).toBe('?page=3');
		expect(lists()).toBe(1);
		expect(screen.getByRole('region', { name: m.selection_selected({ count: '1' }) })).toBeTruthy();
	});
});

describe('a selection by link', () => {
	it('lists exactly the documents a link names, with a chip that ends it', async () => {
		testPage.url = new URL('http://lekto/ui/documents?ids=9b653410,ab12cd34');
		const api = archiveApi({
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'd1', title: 'Eins' })],
				next_cursor: null
			})
		});
		vi.stubGlobal('fetch', api);
		const user = userEvent.setup();
		render(Page);
		await screen.findByText('Eins');
		const named = (path: string) =>
			calls(api).some(
				(call) =>
					call.startsWith(`GET ${path}?`) &&
					call.includes('ids=9b653410') &&
					call.includes('ids=ab12cd34')
			);
		expect(named('/api/v1/documents')).toBe(true);
		expect(named('/api/v1/documents/count')).toBe(true);
		await waitFor(() => expect(named('/api/v1/documents/facets')).toBe(true));
		expect(screen.getByText(m.selection_chip({ count: 2 }))).toBeTruthy();

		await user.click(screen.getByRole('button', { name: m.selection_chip_remove() }));
		expect(vi.mocked(goto).mock.lastCall?.[0]).toBe('/ui/documents');
	});

	it('leaves the remembered filters as they are', async () => {
		rememberFilters({ ...NO_FILTERS, contacts: ['c1'] }, OWNER);
		testPage.url = new URL('http://lekto/ui/documents?ids=9b653410');
		vi.mocked(goto).mockClear();
		vi.stubGlobal(
			'fetch',
			archiveApi({ 'GET /api/v1/documents': () => ({ items: [], next_cursor: null }) })
		);
		render(Page);
		await screen.findByText(m.selection_chip({ count: 1 }));
		expect(goto).not.toHaveBeenCalled();
	});
});

describe('the archive as its search, its sort and its links change', () => {
	/** The page at `address` (words in `testPage.state` stay), going where it navigates to. */
	function at(address: string, routes: Routes = {}) {
		vi.mocked(goto).mockImplementation(fakeGoto);
		onTestFinished(() => void vi.mocked(goto).mockReset());
		const state = testPage.state;
		goTo(address);
		testPage.state = state;
		const row = () => listedOf({ id: 'd1', title: 'Strom' });
		const api = archiveApi({
			'GET /api/v1/documents': () => ({ items: [row()], next_cursor: null }),
			'GET /api/v1/documents/count': () => ({ total: 200 }),
			'POST /api/v1/documents/search': () => searchPageOf([row()], { estimated_total: 200 }),
			...routes
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		return userEvent.setup();
	}
	const sortTo = async (from: string, to: string) =>
		takeFromMenu(
			(await screen.findAllByRole('button', { name: m.sort_current({ label: from }) }))[0],
			to,
			'menuitemradio'
		);

	it.each([
		['another sort by a field', '?sort=title&tag=t1'],
		['the documents a link names', '?ids=a1&tag=t1']
	])('searches every document by the sort of a search, not by %s', async (_, search) => {
		const user = at(`/ui/documents${search}`);
		const [field] = screen.getAllByRole('searchbox', { name: m.documents_search_label() });
		await user.type(field, 'Strom{Enter}');
		await waitFor(() => expect(testPage.url.search).toBe('?tag=t1'));
	});

	it('leaves the field of a sort behind once another sort is chosen', async () => {
		at('/ui/documents?sort=field&sort_field=f1', {
			'GET /api/v1/fields': () => [fieldOf({ id: 'f1', name: 'Betrag', data_type: 'amount' })]
		});
		await sortTo(sortLabel('field', { name: 'Betrag', data_type: 'amount' }), m.sort_title_asc());
		await waitFor(() => expect(testPage.url.search).toBe('?sort=title'));
	});

	it('remembers a sort chosen for a search for the next search', async () => {
		testPage.state = { words: 'Strom', by: OWNER };
		at('/ui/documents');
		await sortTo(m.sort_relevance(), m.sort_title_asc());
		await waitFor(() => expect(sortOf(new URLSearchParams(), true)).toBe('title'));
		expect(sortOf(new URLSearchParams(), false)).toBe('-document_date');
	});

	it('names the page it now stands on in the link after another page size', async () => {
		rememberPageSize('documents', 25);
		at('/ui/documents?page=3');
		const size = await screen.findByRole('button', { name: m.pagination_size({ size: '25' }) });
		await takeFromMenu(size, m.pagination_size({ size: '100' }), 'menuitemradio');
		await waitFor(() => expect(testPage.url.search).not.toContain('page=3'));
	});

	it('takes the search field at once when opened by the magnifier of another page', async () => {
		onTestFinished(() => void (location.hash = ''));
		location.hash = '#search';
		// jsdom lays nothing out: every field counts as shown.
		vi.spyOn(HTMLElement.prototype, 'offsetParent', 'get').mockReturnValue(document.body);
		at('/ui/documents');
		await waitFor(() =>
			expect(screen.getAllByRole('searchbox', { name: m.documents_search_label() })).toContain(
				document.activeElement
			)
		);
	});

	it('takes over the layout and the sort its lens was saved with', async () => {
		const lens = lensOf();
		const user = at('/ui/documents?lens=l1', {
			'GET /api/v1/lenses': () => [lens],
			'GET /api/v1/documents/stream': () => ({ lanes: [], truncated: false }),
			'PATCH /api/v1/lenses/l1': () => ({ ...lens, layout: 'stream', sort: 'title' })
		});
		await screen.findByText('Strom');
		await user.click((await screen.findAllByRole('button', { name: m.lens_edit() }))[0]);
		const editor = await screen.findByRole('dialog', { name: m.lens_edit() });
		await user.click(within(editor).getByRole('button', { name: m.save() }));
		expect(await screen.findByText(m.stream_none())).toBeTruthy();
		await waitFor(() => expect(testPage.url.search).toBe('?lens=l1&sort=title'));
	});

	it.each([
		['the index is not reachable', 'search_index_unavailable', true],
		['the search fails otherwise', 'search_not_configured', false]
	] as const)('offers the list without words where %s: %s', async (_, code, offered) => {
		testPage.state = { words: 'Strom', by: OWNER };
		const user = at('/ui/documents', {
			'POST /api/v1/documents/search': () => problem(503, { code })
		});
		await screen.findByRole('button', { name: m.retry() });
		const without = screen.queryByRole('button', { name: m.search_without_words() });
		expect(without !== null).toBe(offered);
		if (!without) return;
		await user.click(without);
		expect(await screen.findByText('Strom')).toBeTruthy(); // the document, listed
		expect(testPage.state.words).toBe('');
	});

	it.each([
		['the list', {}, true],
		['a search', { words: 'Strom', by: OWNER }, false]
	])('counts the documents in the filter bar beside %s: %s, %s', async (_, entry, counted) => {
		desktop.override(true);
		onTestFinished(() => desktop.override(null));
		testPage.state = entry;
		at('/ui/documents', {
			'GET /api/v1/documents/facets': () => ({ ...NO_FACETS, total: 200 })
		});
		await screen.findByText('Strom');
		await answered();
		const bar = within(await screen.findByRole('complementary', { name: m.filters_title() }));
		const count = bar.queryByText(m.documents_total({ count: '200' }));
		expect(count !== null).toBe(counted);
	});

	it('says nothing of the meaning of a search where the installation searches by words', async () => {
		testPage.state = { words: 'Strom', by: OWNER };
		at('/ui/documents', {
			'POST /api/v1/documents/search': () =>
				searchPageOf([listedOf({ id: 'd1', title: 'Strom' })], { reason: TOO_LATE })
		});
		await screen.findByText('Strom');
		await answered();
		expect(screen.queryByText(tooLate(), { exact: false })).toBeNull();
	});
});
