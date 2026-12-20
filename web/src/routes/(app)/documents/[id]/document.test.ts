// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import type { Facts } from '#lib/facts.ts';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { documentOf, inboxItem, listedOf, OWNER, summaryOf } from '#lib/testing/documents.ts';
import {
	calls,
	fakeApi,
	json,
	masterData,
	noContent,
	notFound,
	pdf,
	problem
} from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { returnTo } from '#lib/return-to.svelte.ts';
import Page from './+page.svelte';
import { streamEvents } from '#lib/testing/events.ts';
import { elapse, fakeTime } from '#lib/testing/time.ts';

type Document = components['schemas']['DocumentDetails'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
// pdf.js stands in: an archive opens as two A4 pages that are never drawn.
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => ({
	getDocument: () => ({
		promise: Promise.resolve({
			numPages: 2,
			getPage: async () => ({ getViewport: () => ({ width: 595, height: 842 }) })
		}),
		destroy: async () => {}
	}),
	GlobalWorkerOptions: { workerSrc: '' }
}));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));

let emit: ((type: string, data?: object) => void) | null = null;

/** The routes of one document's view. */
function documentRoutes(id: string, current: () => Document): Parameters<typeof fakeApi>[0] {
	return {
		[`GET /api/v1/documents/${id}`]: () => current(),
		[`GET /api/v1/documents/${id}/review`]: () => ({ document: current(), open: [], nodes: [] }),
		[`GET /api/v1/documents/${id}/reading`]: () => ({
			vision: false,
			asked: false,
			pages: [],
			advice: null
		}),
		[`GET /api/v1/documents/${id}/series`]: () => null,
		[`GET /api/v1/documents/${id}/relations`]: () => ({
			refers_to: [],
			referred_by: [],
			suggested: [],
			editable: true
		}),
		// The properties tab says so; the test looks at seen.
		[`GET /api/v1/documents/${id}/files`]: () => notFound('document', id),
		[`GET /api/v1/documents/${id}/archive`]: () => pdf(),
		[`GET /api/v1/documents/${id}/resubmission`]: () => ({ resubmission: null, rules: [] }),
		[`GET /api/v1/documents/${id}/retention`]: () => ({
			retention: null,
			done: true,
			sources: []
		}),
		// Confirming answers 202 with the document as it is now.
		[`POST /api/v1/documents/${id}/confirm`]: () => json(current(), 202),
		[`PUT /api/v1/documents/${id}/seen`]: () => noContent(),
		[`DELETE /api/v1/documents/${id}/seen`]: () => noContent()
	};
}

function serve(current: () => Document, routes: Parameters<typeof fakeApi>[0] = {}) {
	const api = fakeApi({
		...masterData(),
		...documentRoutes('doc-1', current),
		'GET /api/v1/pipeline': () => ({
			nodes: [],
			vision: null,
			logo_fetch: false,
			meaning_search: false
		}),
		'GET /api/v1/inbox/summary': () => summaryOf(),
		'GET /api/v1/proposals': () => [],
		...routes
	});
	vi.stubGlobal('fetch', api);
	return api;
}

/** doc-1 waiting for a decision (yellow), with what its review asks and without an original. */
function waiting() {
	const yellow = documentOf({
		lane: 'yellow',
		processing: { ...documentOf().processing, status: 'review' }
	});
	const routes = {
		'GET /api/v1/documents/doc-1/review': () => ({
			document: yellow,
			open: [{ node: 'judge', outcome: 'uncertain', reason: 'Widerspruch', fields: [] }],
			nodes: []
		}),
		'GET /api/v1/documents/doc-1/original': () => new Response('', { status: 404 })
	};
	return { yellow, routes };
}

const seen = (api: ReturnType<typeof fakeApi>) =>
	calls(api).filter((call) => call === 'PUT /api/v1/documents/doc-1/seen');

beforeEach(() => {
	// jsdom has none; the viewer watches its pages with one.
	vi.stubGlobal(
		'IntersectionObserver',
		class {
			observe() {}
			unobserve() {}
			disconnect() {}
		}
	);
	goTo('/ui/documents/doc-1?tab=properties', { id: 'doc-1' });
	vi.mocked(goto).mockClear();
	signIn('user', { id: OWNER });
	emit = streamEvents();
});

afterEach(() => {
	// jsdom has none: some tests give one.
	delete (Element.prototype as Partial<Element>).scrollIntoView;
	phone.override(null);
	events.stop();
	session.clear();
	localStorage.clear();
});

describe('a short id', () => {
	it('goes on to the whole id of the document it names', async () => {
		goTo('/ui/documents/9b653410?tab=properties', { id: '9b653410' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({ items: [documentOf({ lane: 'green' })] })
		});
		render(Page);
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?tab=properties', {
				replace: true,
				reset: false
			})
		);
		expect(calls(api)).not.toContain('GET /api/v1/documents/9b653410');
	});

	it('shows none it does not find', async () => {
		goTo('/ui/documents/9b653410', { id: '9b653410' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({ items: [] })
		});
		render(Page);
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		expect(goto).not.toHaveBeenCalled();
	});
});

describe('the frame of the page', () => {
	it('keeps one title while the document loads and when it cannot be found', async () => {
		serve(() => documentOf(), {
			'GET /api/v1/documents/doc-1': () => notFound('document', 'doc-1')
		});
		render(Page);
		expect(screen.getByRole('heading', { level: 1, name: m.document_generic() })).toBeTruthy();
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
	});

	it.each([
		[404, () => notFound('document', 'doc-1'), () => m.document_not_found()],
		[
			422,
			() =>
				problem(422, {
					errors: [{ field: 'id', code: 'input_not_id', message: 'Input should be a valid UUID' }]
				}),
			() => m.document_not_found()
		],
		[403, () => problem(403, { detail: 'not allowed' }), () => 'not allowed']
	])(
		'says why it cannot load on a %i, without a retry that asks the same again',
		async (_status, answer, text) => {
			const api = serve(() => documentOf(), { 'GET /api/v1/documents/doc-1': answer });
			render(Page);
			expect(await screen.findByText(text(), { exact: false })).toBeTruthy();
			expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
			expect(calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1')).toHaveLength(1);
		}
	);

	it('drops "not found" as soon as it goes to another document', async () => {
		let answer: (() => void) | null = null;
		serve(() => documentOf(), {
			'GET /api/v1/documents/doc-1': () => notFound('document', 'doc-1'),
			'GET /api/v1/documents/doc-2': async () => {
				await new Promise<void>((resolve) => (answer = resolve));
				return documentOf({ id: 'doc-2', title: 'Zweites' });
			}
		});
		render(Page);
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		await waitFor(() => expect(answer).not.toBeNull());
		expect(screen.queryByText(m.document_not_found())).toBeNull(); // while doc-2 still loads
	});

	it('steps on to another document while the pages of the one before stand', async () => {
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		let answer: (() => void) | null = null;
		serve(() => documentOf(), {
			...documentRoutes('doc-2', () => documentOf({ id: 'doc-2', title: 'Zweites' })),
			'GET /api/v1/documents/doc-2': async () => {
				await new Promise<void>((resolve) => (answer = resolve));
				return documentOf({ id: 'doc-2', title: 'Zweites' });
			}
		});
		render(Page);
		const firstPage = () =>
			screen.queryAllByRole('img', { name: m.pdf_page({ current: '1', total: '2' }) });
		await waitFor(() => expect(firstPage()).toHaveLength(1));
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		await waitFor(() => expect(answer).not.toBeNull());
		// While it loads: the frame of the page, not the document before.
		expect(screen.getByRole('heading', { level: 1, name: m.document_generic() })).toBeTruthy();
		expect(screen.queryByRole('heading', { name: 'Stromrechnung' })).toBeNull();
		expect(globalThis.document.title).toBe(`${m.nav_documents()} · ${m.app_name()}`);
		answer!();
		expect(await screen.findByRole('heading', { level: 1, name: 'Zweites' })).toBeTruthy();
		await waitFor(() => expect(firstPage()).toHaveLength(1));
	});

	it('steps back from a document not found to the one before', async () => {
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		let again: (() => void) | null = null;
		let reads = 0;
		serve(() => documentOf(), {
			'GET /api/v1/documents/doc-1': async () => {
				reads += 1;
				if (reads > 1) await new Promise<void>((resolve) => (again = resolve));
				return documentOf();
			},
			'GET /api/v1/documents/doc-2': () => notFound('document', 'doc-2')
		});
		render(Page);
		expect(await screen.findByRole('heading', { level: 1, name: 'Stromrechnung' })).toBeTruthy();
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		await waitFor(() => expect(again).not.toBeNull());
		// While it is read anew: not what was said of the other one.
		expect(screen.queryByText(m.document_not_found())).toBeNull();
		again!();
		expect(await screen.findByRole('heading', { level: 1, name: 'Stromrechnung' })).toBeTruthy();
	});

	it('asks the facts beside the review and the reading, not after them', async () => {
		let review: (() => void) | null = null;
		// Read again: it has its text, and so facts to ask.
		const read = documentOf({ lane: 'green', processing: { ...documentOf().processing, run: 2 } });
		const api = serve(() => read, {
			'GET /api/v1/documents/doc-1/review': async () => {
				await new Promise<void>((resolve) => (review = resolve));
				return { fields: [] };
			},
			'GET /api/v1/documents/doc-1/facts': () => ({ facts: [], codes: [] })
		});
		render(Page);
		await waitFor(() => expect(review).not.toBeNull());
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/documents/doc-1/facts'));
		review!();
	});

	it('says so when the open document is gone on reading it anew', async () => {
		let gone = false;
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/doc-1': () =>
				gone ? notFound('document', 'doc-1') : documentOf({ lane: 'green' })
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		gone = true;
		emit?.('document.updated', { document_id: 'doc-1', fields: ['tags'] });
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
	});

	it('leaves a document deleted elsewhere the way the person came, once', async () => {
		serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		emit?.('document.deleted', { document_id: 'doc-1' });
		emit?.('document.deleted', { document_id: 'doc-1' });
		await waitFor(() => expect(goto).toHaveBeenCalled());
		expect(vi.mocked(goto).mock.calls).toEqual([
			['/ui/documents', { state: { words: '', by: OWNER }, persistState: true }]
		]);
	});

	it('stays on a document put in the trash elsewhere, and shows it so', async () => {
		let trashed = false;
		const trash = {
			trashed_at: '2026-12-09T10:00:00Z',
			trashed_by: null,
			reason: 'deleted' as const,
			merged_into: null,
			split_into: [],
			purge_at: '2027-01-08T10:00:00Z'
		};
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/doc-1': () =>
				documentOf({ lane: 'green', trash: trashed ? trash : null })
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		trashed = true;
		emit?.('document.trashed', { document_id: 'doc-1' });
		expect(await screen.findByText(m.trash_badge())).toBeTruthy();
		expect(goto).not.toHaveBeenCalled();
	});

	it('leaves a document deleted elsewhere for the inbox it came from', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': () => ({ items: [], next_cursor: null })
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		emit?.('document.deleted', { document_id: 'doc-1' });
		// With the place one stood at in the inbox, where it is known (none here).
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/inbox', { state: {}, persistState: true })
		);
	});

	it('leaves a document deleted elsewhere that took the place of the one before', async () => {
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		// doc-2 held red for its file, which lies in the trash as doc-1; doc-1 restored for it.
		const held = documentOf({
			id: 'doc-2',
			title: 'Scan Dezember',
			lane: 'red',
			processing: { ...documentOf().processing, status: 'failed' }
		});
		const trash = {
			trashed_at: '2026-12-09T10:00:00Z',
			trashed_by: null,
			reason: 'deleted' as const,
			merged_into: null,
			split_into: [],
			purge_at: '2027-01-08T10:00:00Z'
		};
		let restored = false;
		serve(() => documentOf({ lane: 'green', trash: restored ? null : trash }), {
			...documentRoutes('doc-2', () => held),
			'GET /api/v1/documents/doc-2/review': () => ({
				document: held,
				open: [
					{
						node: 'receive',
						outcome: 'failed',
						reason: 'file in trash',
						reasons: [{ code: 'file_in_trash', params: { id: 'doc-1' } }],
						fields: []
					}
				],
				nodes: []
			}),
			'GET /api/v1/documents/doc-2/original': () => new Response('', { status: 404 }),
			'POST /api/v1/documents/doc-1/restore': () => {
				restored = true;
				return documentOf({ lane: 'green' });
			}
		});
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.trash_restore_old() }));
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1', { replace: true })
		);
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		vi.mocked(goto).mockClear();
		emit?.('document.deleted', { document_id: 'doc-1' });
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/documents', {
				state: { words: '', by: OWNER },
				persistState: true
			})
		);
	});
});

describe('the properties tab', () => {
	it('lets an editor change the resubmission and the retention date, a reader neither', async () => {
		serve(() => documentOf());
		const { unmount } = render(Page);
		const card = await screen.findByRole('region', { name: m.keeping_title() });
		expect(
			await within(card).findByRole('button', { name: m.keeping_change_retention() })
		).toBeTruthy();
		expect(within(card).getByRole('button', { name: m.document_resubmit() })).toBeTruthy();
		unmount();
		const api = serve(() => documentOf({ access: 'read' }));
		render(Page);
		const read = await screen.findByRole('region', { name: m.keeping_title() });
		expect(await within(read).findByText(m.retention_none())).toBeTruthy();
		expect(within(read).queryByRole('button')).toBeNull();
		expect(calls(api)).not.toContain('GET /api/v1/documents/doc-1/resubmission');
	});
});

describe('the document view and seen', () => {
	it('reports seen when it opens, and refreshes the counter', async () => {
		const api = serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/inbox/summary'));
		// Further loads of the same document report nothing new.
		emit?.('document.updated', { document_id: 'doc-1', fields: ['title'] });
		await waitFor(() =>
			expect(calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1')).toHaveLength(2)
		);
		expect(seen(api)).toHaveLength(1);
	});

	it('loads the document once after a burst of events of a run', async () => {
		// A run sends two events for each node, some of them side by side.
		fakeTime(); // the page gathers a burst for a while (`coalesced`): it passes at once
		const api = serve(() => documentOf({ lane: null }));
		render(Page);
		await vi.waitFor(() => expect(seen(api)).toHaveLength(1));
		for (const node of ['signal_llm', 'signal_classifier', 'signal_neighbours', 'signal_facts']) {
			emit?.('document.node_started', { document_id: 'doc-1', node, run: 1 });
			emit?.('document.node_completed', { document_id: 'doc-1', node, run: 1, outcome: 'ok' });
		}
		const loads = () => calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1');
		await elapse(1000);
		expect(loads()).toHaveLength(2);
		await elapse(10_000);
		expect(loads()).toHaveLength(2);
	});

	it('asks for no facts before the document has its text', async () => {
		const api = serve(() => documentOf({ lane: null }));
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		expect(calls(api)).not.toContain('GET /api/v1/documents/doc-1/facts');
	});

	it('reports seen again when the open document turns green', async () => {
		let current = documentOf({ lane: null });
		const api = serve(() => current);
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		emit?.('document.node_completed', { document_id: 'doc-1', node: 'ocr', run: 1, outcome: 'ok' });
		await waitFor(() =>
			expect(calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1')).toHaveLength(2)
		);
		expect(seen(api)).toHaveLength(1);
		current = documentOf({ lane: 'green' });
		emit?.('document.lane_changed', { document_id: 'doc-1', old: null, new: 'green' });
		await waitFor(() => expect(seen(api)).toHaveLength(2));
	});

	it('reports seen of a document opened from the inbox once the inbox is known', async () => {
		goTo('/ui/documents/doc-1?from=inbox&tab=properties', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': () => ({
				items: [inboxItem('new', { id: 'doc-0' }), inboxItem('new', { id: 'doc-1' })],
				next_cursor: null
			})
		});
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		const order = calls(api);
		expect(order.indexOf('GET /api/v1/inbox?limit=200')).toBeLessThan(
			order.indexOf('PUT /api/v1/documents/doc-1/seen')
		);
		expect(await screen.findByText(m.doc_inbox_position({ position: 2, total: 2 }))).toBeTruthy();
	});

	it('finds its place in the inbox beyond the first page', async () => {
		goTo('/ui/documents/doc-1?from=inbox&tab=properties', { id: 'doc-1' });
		const first = Array.from({ length: 200 }, (_, n) => inboxItem('new', { id: `doc-a${n}` }));
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': (_, url) =>
				url.searchParams.get('cursor') === 'page-2'
					? { items: [inboxItem('new', { id: 'doc-1' })], next_cursor: null }
					: { items: first, next_cursor: 'page-2' }
		});
		render(Page);
		expect(
			await screen.findByText(m.doc_inbox_position({ position: 201, total: 201 }))
		).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/inbox?limit=200&cursor=page-2');
	});

	it('steps once through a document the inbox lists under several questions', async () => {
		goTo('/ui/documents/doc-1?from=inbox&tab=properties', { id: 'doc-1' });
		const listed = (id: string, group: 'contact' | 'topic' | 'document_type') =>
			inboxItem('review', { id }, { group });
		// Under two questions on the first page, under a third on the next.
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': (_, url) =>
				url.searchParams.get('cursor') === 'page-2'
					? {
							items: [listed('doc-0', 'document_type'), listed('doc-1', 'document_type')],
							next_cursor: null
						}
					: {
							items: [
								listed('doc-0', 'contact'),
								listed('doc-1', 'contact'),
								listed('doc-1', 'topic')
							],
							next_cursor: 'page-2'
						}
		});
		render(Page);
		expect(await screen.findByText(m.doc_inbox_position({ position: 2, total: 2 }))).toBeTruthy();
	});
});

describe('the inbox while one document is open', () => {
	it('drops another document once it left the inbox, read anew', async () => {
		fakeTime(); // the page gathers events for a while (`coalesced`): it passes at once
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		let items = ['doc-1', 'doc-2', 'doc-3'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': () => ({
				items: items.map((id) => inboxItem('review', { id })),
				next_cursor: null
			})
		});
		render(Page);
		const position = (total: number) =>
			vi.waitFor(() => screen.getByText(m.doc_inbox_position({ position: 1, total })));
		expect(await position(3)).toBeTruthy();
		const read = () => calls(api).filter((call) => call.startsWith('GET /api/v1/inbox?')).length;
		const before = read();
		// Someone confirmed doc-2 elsewhere: it turned green.
		items = ['doc-1', 'doc-3'];
		emit?.('document.lane_changed', { document_id: 'doc-2', old: 'yellow', new: 'green' });
		await elapse(1000);
		expect(await position(2)).toBeTruthy();
		expect(read()).toBe(before + 1);
		// A document outside the inbox changes: nothing to read.
		emit?.('document.updated', { document_id: 'doc-elsewhere', fields: ['title'] });
		emit?.('document.node_completed', { document_id: 'doc-3', node: 'ocr' });
		await elapse(10_000);
		expect(read()).toBe(before + 1);
	});

	it('drops a deleted one without reading the inbox', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox': () => ({
				items: ['doc-1', 'doc-2'].map((id) => inboxItem('review', { id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_inbox_position({ position: 1, total: 2 }))).toBeTruthy();
		const read = calls(api).filter((call) => call.startsWith('GET /api/v1/inbox?')).length;
		emit?.('document.deleted', { document_id: 'doc-2' });
		expect(await screen.findByText(m.doc_inbox_position({ position: 1, total: 1 }))).toBeTruthy();
		expect(calls(api).filter((call) => call.startsWith('GET /api/v1/inbox?'))).toHaveLength(read);
	});
});

describe('confirming from the inbox', () => {
	it('opens next the document that waits for a decision', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const { yellow, routes } = waiting();
		const api = serve(() => yellow, {
			...routes,
			'GET /api/v1/inbox': () => ({
				items: [
					inboxItem('review', { id: 'doc-1' }),
					inboxItem('new', { id: 'doc-new' }),
					inboxItem('processing', { id: 'doc-running' }),
					inboxItem('intervene', { id: 'doc-red' })
				],
				next_cursor: null
			})
		});
		render(Page);
		const next = await screen.findByRole('checkbox', { name: m.review_next_document() });
		expect((next as HTMLInputElement).checked).toBe(true);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents/doc-1/confirm'));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents/doc-red?from=inbox'));
	});

	it('goes back to the inbox when nothing else waits for a decision', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const { yellow, routes } = waiting();
		serve(() => yellow, {
			...routes,
			'GET /api/v1/inbox': () => ({
				items: [inboxItem('review', { id: 'doc-1' }), inboxItem('new', { id: 'doc-new' })],
				next_cursor: null
			})
		});
		render(Page);
		const confirm = await screen.findByRole('button', { name: m.review_confirm() });
		expect(screen.queryByRole('checkbox', { name: m.review_next_document() })).toBeNull();
		await userEvent.click(confirm);
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/inbox'));
	});

	it('offers next no document confirmed before', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const yellow = (id: string) =>
			documentOf({
				id,
				lane: 'yellow',
				processing: { ...documentOf().processing, status: 'review' }
			});
		const open = (id: string) => () => ({
			document: yellow(id),
			open: [{ node: 'judge', outcome: 'uncertain', reason: 'Widerspruch', fields: [] }],
			nodes: []
		});
		let confirmedOne = false;
		const api = serve(() => yellow('doc-1'), {
			'GET /api/v1/documents/doc-1/review': open('doc-1'),
			...documentRoutes('doc-2', () => yellow('doc-2')),
			'GET /api/v1/documents/doc-2/review': open('doc-2'),
			'POST /api/v1/documents/doc-1/confirm': () => {
				confirmedOne = true;
				return yellow('doc-1');
			},
			// Once confirmed, doc-1 is processed on: it waits for no decision any more.
			'GET /api/v1/inbox': () => ({
				items: confirmedOne
					? [inboxItem('review', { id: 'doc-2' }), inboxItem('processing', { id: 'doc-1' })]
					: [inboxItem('review', { id: 'doc-1' }), inboxItem('review', { id: 'doc-2' })],
				next_cursor: null
			})
		});
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.review_confirm() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents/doc-2?from=inbox'));
		goTo('/ui/documents/doc-2?from=inbox', { id: 'doc-2' });
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/documents/doc-2/review'));
		await waitFor(() =>
			expect(screen.queryByRole('checkbox', { name: m.review_next_document() })).toBeNull()
		);
		await userEvent.click(await screen.findByRole('button', { name: m.review_confirm() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents/doc-2/confirm'));
		await waitFor(() => expect(goto).toHaveBeenLastCalledWith('/ui/inbox'));
	});
});

describe('the document tab', () => {
	const TEXT = 'Kundennummer EBeschV 4711\n\f\nSeite zwei';
	const FACTS: Facts = {
		contact_id: null,
		editable: false,
		named: [],
		identifiers: [
			{
				kind: 'customer_number',
				value: 'EBeschV',
				contact_id: null,
				in_text: true,
				in_code: false,
				origins: ['pattern'],
				state: 'found',
				kept: true,
				spans: [{ start: 13, end: 20, locations: [] }],
				other_contacts: null
			}
		],
		codes: []
	};
	const readable = {
		'GET /api/v1/documents/doc-1/text': () => ({
			text: TEXT,
			offset: 0,
			total_length: TEXT.length,
			next_offset: null
		}),
		'GET /api/v1/documents/doc-1/facts': () => FACTS
	};
	// Read again: it has its text.
	const parsed = () =>
		documentOf({ lane: 'green', processing: { ...documentOf().processing, run: 2 } });
	const titleField = () =>
		globalThis.document.getElementById('doc-title') as HTMLInputElement | null;

	it('opens a link of before on the text and the facts, and marks a fact in the text', async () => {
		Element.prototype.scrollIntoView = vi.fn();
		goTo('/ui/documents/doc-1?tab=content', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		const facts = await screen.findByRole('complementary', { name: m.facts_title() });
		await waitFor(() =>
			expect(globalThis.document.querySelector('[data-page="1"]')).not.toBeNull()
		);
		await userEvent.click(await within(facts).findByRole('button', { name: /EBeschV/ }));
		expect(globalThis.document.querySelector('mark[data-mark]')?.textContent).toBe('EBeschV');
		// Nothing is remembered in the browser; a switch puts the view in the link.
		expect(localStorage.getItem('lekto.document.view')).toBeNull();
		const left = screen.getByRole('group', { name: m.view_left() });
		await userEvent.click(within(left).getByRole('button', { name: m.view_pages() }));
		expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?left=pages&right=facts', {
			replace: true,
			reset: false
		});
	});

	it('shows a page a link of the processing view asks for, then forgets it', async () => {
		goTo('/ui/documents/doc-1?left=pages&right=form&page=2', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?left=pages&right=form', {
				replace: true,
				reset: false
			})
		);
	});

	it('marks the quote of a field in the text while the field is hovered', async () => {
		goTo('/ui/documents/doc-1?left=text&right=form', { id: 'doc-1' });
		const dated = () => ({ ...parsed(), document_date: '2026-03-12' });
		const date = {
			field: 'document_date',
			outcome: 'ok',
			confidence: 1,
			reason: null,
			proposed: null,
			evidence: 'EBeschV 4711',
			value: '2026-03-12',
			suggestion: null,
			new_name: null,
			quote_shows_value: true,
			locations: [{ page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] }],
			candidates: []
		};
		serve(dated, {
			...readable,
			'GET /api/v1/documents/doc-1/review': () => ({
				document: dated(),
				open: [],
				nodes: [{ node: 'fields', run: 2, outcome: 'ok', reason: null, fields: [date] }]
			})
		});
		render(Page);
		await waitFor(() =>
			expect(globalThis.document.querySelector('[data-page="1"]')).not.toBeNull()
		);
		await fireEvent.mouseEnter(await screen.findByRole('group', { name: m.field_date() }));
		await waitFor(() =>
			expect(globalThis.document.querySelector('mark[data-mark]')?.textContent).toBe('EBeschV 4711')
		);
		// Gone once the pointer leaves the field.
		await fireEvent.mouseLeave(screen.getByRole('group', { name: m.field_date() }));
		await waitFor(() => expect(globalThis.document.querySelector('mark[data-mark]')).toBeNull());
	});

	it('keeps what was typed in the form while the facts are shown', async () => {
		goTo('/ui/documents/doc-1?left=text&right=form', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		await waitFor(() => expect(titleField()).not.toBeNull());
		await userEvent.clear(titleField()!);
		await userEvent.type(titleField()!, 'Neu');
		goTo('/ui/documents/doc-1?left=text&right=facts', { id: 'doc-1' });
		await screen.findByRole('complementary', { name: m.facts_title() });
		// Hidden, not gone.
		expect(screen.queryByRole('form', { name: m.edit_title() })).toBeNull();
		expect(titleField()?.value).toBe('Neu');
		goTo('/ui/documents/doc-1?left=text&right=form', { id: 'doc-1' });
		await waitFor(() => expect(screen.getByRole('form', { name: m.edit_title() })).toBeTruthy());
		expect(titleField()?.value).toBe('Neu');
	});

	it('keeps the document and what is typed when reading it anew fails', async () => {
		// Every event of the open document reads it anew.
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		let down = false;
		goTo('/ui/documents/doc-1?left=text&right=form', { id: 'doc-1' });
		const api = serve(parsed, {
			...readable,
			'GET /api/v1/documents/doc-1': () => (down ? problem(503) : parsed())
		});
		render(Page);
		await waitFor(() => expect(titleField()).not.toBeNull());
		await userEvent.clear(titleField()!);
		await userEvent.type(titleField()!, 'Neu');
		const loads = () => calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1');
		const before = loads().length;
		down = true;
		emit?.('document.updated', { document_id: 'doc-1', fields: ['tags'] });
		await waitFor(() => expect(failed).toHaveBeenCalledTimes(1));
		expect(loads()).toHaveLength(before + 1);
		expect(titleField()?.value).toBe('Neu');
		expect(screen.getByRole('form', { name: m.edit_title() })).toBeTruthy();
		failed.mockRestore();
	});

	it('shows a pane chosen deep down the one before from its start, on a phone', async () => {
		phone.override(true);
		const scrolled = vi.fn();
		Element.prototype.scrollIntoView = scrolled;
		goTo('/ui/documents/doc-1?left=text&right=facts', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		const bar = await screen.findByRole('group', { name: m.view_pane() });
		// Far down the text: the panes start above the window.
		vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({
			top: -2000,
			bottom: 400,
			left: 0,
			right: 390
		} as DOMRect);
		await userEvent.click(within(bar).getByRole('button', { name: m.view_facts() }));
		await waitFor(() => expect(scrolled).toHaveBeenCalledWith({ block: 'start' }));
		vi.restoreAllMocks();
	});

	it('shows one pane at a time on a phone, and a tapped fact where it stands', async () => {
		phone.override(true);
		Element.prototype.scrollIntoView = vi.fn();
		goTo('/ui/documents/doc-1?left=text&right=facts', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		const bar = await screen.findByRole('group', { name: m.view_pane() });
		// The text pane as it is seen: a hidden one is no region to anybody.
		const text = () => screen.queryByRole('region', { name: m.view_text() });
		await waitFor(() =>
			expect(globalThis.document.querySelector('[data-page="1"]')).not.toBeNull()
		);
		expect(text()).not.toBeNull();
		// The bar of four instead of the panes' switches; the right pane hidden.
		expect(screen.queryByRole('group', { name: m.view_left() })).toBeNull();
		expect(screen.queryByRole('complementary', { name: m.facts_title() })).toBeNull();
		await userEvent.click(within(bar).getByRole('button', { name: m.view_facts() }));
		const facts = await screen.findByRole('complementary', { name: m.facts_title() });
		expect(text()).toBeNull();
		// A tap on a fact shows the text again, the fact marked in it.
		await userEvent.click(await within(facts).findByRole('button', { name: /EBeschV/ }));
		await waitFor(() => expect(text()).not.toBeNull());
		expect(globalThis.document.querySelector('mark[data-mark]')?.textContent).toBe('EBeschV');
		const shown = within(bar).getByRole('button', { name: m.view_text() });
		expect(shown.getAttribute('aria-pressed')).toBe('true');
		// The pages: the left pane shows them, the link says so.
		await userEvent.click(within(bar).getByRole('button', { name: m.view_pages() }));
		expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?left=pages&right=facts', {
			replace: true,
			reset: false
		});
	});

	it('shows the form with E where it is hidden', async () => {
		goTo('/ui/documents/doc-1?left=text&right=facts', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		await screen.findByRole('complementary', { name: m.facts_title() });
		await userEvent.keyboard('e');
		expect(goto).toHaveBeenCalledWith('/ui/documents/doc-1?left=text&right=form', {
			replace: true,
			reset: false
		});
	});

	it('goes into the form with E', async () => {
		goTo('/ui/documents/doc-1?left=text&right=form', { id: 'doc-1' });
		serve(parsed, readable);
		render(Page);
		await waitFor(() => expect(titleField()).not.toBeNull());
		await userEvent.keyboard('e');
		await waitFor(() => expect(globalThis.document.activeElement).toBe(titleField()));
		expect(titleField()?.value).toBe(parsed().title);
	});
});

describe('the keys of the page (`lib/shortcuts.ts`)', () => {
	it('go to the tabs with 1 to 3', async () => {
		serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		vi.mocked(goto).mockClear();
		await userEvent.keyboard('132');
		expect(vi.mocked(goto).mock.calls.map(([href]) => href)).toEqual([
			'/ui/documents/doc-1',
			'/ui/documents/doc-1?tab=processing',
			'/ui/documents/doc-1?tab=properties'
		]);
	});
});

describe('opened from the document list', () => {
	// Before the list was shown in this tab: `returnTo` keeps it from then on.
	it('knows no neighbours without the list in this tab', async () => {
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await screen.findByRole('heading', { level: 1 });
		expect(calls(api).some((call) => call.startsWith('GET /api/v1/documents?'))).toBe(false);
		expect(screen.queryByRole('navigation', { name: m.doc_list_nav() })).toBeNull();
		// Back in the list the focus stands on it, if it is there.
		expect(returnTo.takeDocument()).toEqual({ id: 'doc-1', order: [] });
	});
	it("shows its place among the list's documents, and keeps it once it left the filter", async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1&sort=title' }, '');
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		let ids = ['doc-0', 'doc-1', 'doc-2'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({
				items: ids.map((id) => listedOf({ id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		// Back in the list the focus stands on it, or on the nearest of these after it.
		expect(returnTo.takeDocument()).toEqual({ id: 'doc-1', order: ['doc-0', 'doc-1', 'doc-2'] });
		expect(calls(api)).toContain('GET /api/v1/documents?tag_id=t1&sort=title&limit=200');
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByRole('link', { name: m.doc_next() }).getAttribute('href')).toBe(
			'/ui/documents/doc-2?from=list'
		);
		// Saved without the tag: no longer in the list, still between its neighbours.
		ids = ['doc-0', 'doc-2'];
		emit?.('document.updated', { document_id: 'doc-1', fields: ['tags'] });
		await waitFor(() =>
			expect(calls(api).filter((call) => call.startsWith('GET /api/v1/documents?'))).toHaveLength(2)
		);
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
	});

	it('keeps the way back and its place on one line on a phone, saying only where it stands', async () => {
		phone.override(true);
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1' }, '');
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({
				items: ['doc-0', 'doc-1', 'doc-2'].map((id) => listedOf({ id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_position_short({ position: 2, total: 3 }))).toBeTruthy();
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		const row = nav.parentElement!;
		expect(row.className).not.toContain('flex-wrap');
		expect(
			within(row).getByRole('link', { name: m.nav_documents() }).querySelector('.truncate')
		).toBeTruthy();
	});

	it('steps back to a document that left the list while one stepped on from it', async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1' }, '');
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		let ids = ['doc-1', 'doc-2', 'doc-3'];
		serve(() => documentOf({ lane: 'green' }), {
			...documentRoutes('doc-2', () => documentOf({ id: 'doc-2', lane: 'green' })),
			'GET /api/v1/documents': () => ({
				items: ids.map((id) => listedOf({ id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 1, total: 3 }))).toBeTruthy();
		// Saved without the tag, then on to the next one.
		ids = ['doc-2', 'doc-3'];
		goTo('/ui/documents/doc-2?from=list', { id: 'doc-2' });
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByRole('link', { name: m.doc_previous() }).getAttribute('href')).toBe(
			'/ui/documents/doc-1?from=list'
		);
	});

	it('leaves out a document deleted meanwhile, at once', async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t2' }, '');
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({
				items: ['doc-1', 'doc-2', 'doc-3'].map((id) => listedOf({ id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 1, total: 3 }))).toBeTruthy();
		emit?.('document.deleted', { document_id: 'doc-2' });
		expect(await screen.findByText(m.doc_list_position({ position: 1, total: 2 }))).toBeTruthy();
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByRole('link', { name: m.doc_next() }).getAttribute('href')).toBe(
			'/ui/documents/doc-3?from=list'
		);
	});

	it('steps on from a document found gone', async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t3' }, '');
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/doc-2': () => notFound('document', 'doc-2'),
			'GET /api/v1/documents': () => ({
				items: ['doc-1', 'doc-2', 'doc-3'].map((id) => listedOf({ id })),
				next_cursor: null
			})
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 1, total: 3 }))).toBeTruthy();
		goTo('/ui/documents/doc-2?from=list', { id: 'doc-2' });
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		expect(within(nav).getByRole('link', { name: m.doc_next() }).getAttribute('href')).toBe(
			'/ui/documents/doc-3?from=list'
		);
	});
});
