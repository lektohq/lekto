// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import { events } from '#lib/events.svelte.ts';
import { formatNumber } from '#lib/i18n.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { forgetPipeline } from '#lib/pipeline.ts';
import { session } from '#lib/session.svelte.ts';
import {
	documentOf,
	listedOf,
	OWNER,
	summaryOf,
	processingOf,
	reviewOf,
	ruleReviewOf,
	openNode,
	checkOf,
	nodeReviewOf,
	searchPageOf,
	trashOf
} from '#lib/testing/documents.ts';
import { factsOf, foundOf } from '#lib/testing/facts.ts';
import { graphOf, nodeState, pipelineOf } from '#lib/testing/pipeline.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import {
	calls,
	fakeApi,
	masterData,
	noContent,
	notFound,
	pdf,
	pdfWorker,
	problem,
	inTurn,
	held
} from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { returnTo } from '#lib/return-to.svelte.ts';
import type { InboxPlace } from '#lib/step-places.svelte.ts';
import type { Vision } from '#lib/vision.ts';
import Page from './+page.svelte';
import { streamEvents } from '#lib/testing/events.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';

type Document = components['schemas']['DocumentDetails'];
type NodeOutcome = Parameters<typeof nodeState>[1];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => import('#lib/testing/pdfjs.ts'));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));

let emit: ((type: string, data?: object) => void) | null = null;

/** The routes of one document's view. */
function documentRoutes(id: string, current: () => Document): Parameters<typeof fakeApi>[0] {
	return {
		[`GET /api/v1/documents/${id}`]: () => current(),
		[`GET /api/v1/documents/${id}/review`]: () => reviewOf({ document: current() }),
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
		[`POST /api/v1/documents/${id}/confirm`]: () => current(),
		[`PUT /api/v1/documents/${id}/seen`]: () => noContent(),
		[`DELETE /api/v1/documents/${id}/seen`]: () => noContent()
	};
}

function serve(current: () => Document, routes: Parameters<typeof fakeApi>[0] = {}) {
	const api = fakeApi({
		...masterData(),
		...documentRoutes('doc-1', current),
		...pdfWorker,
		'GET /api/v1/pipeline': () => pipelineOf(),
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
		processing: processingOf({ status: 'review' })
	});
	const routes = {
		'GET /api/v1/documents/doc-1/review': () =>
			reviewOf({ document: yellow, open: [openNode('judge', 'Widerspruch')] }),
		'GET /api/v1/documents/doc-1/original': () => new Response('', { status: 404 })
	};
	return { yellow, routes };
}

const seen = (api: ReturnType<typeof fakeApi>) =>
	calls(api).filter((call) => call === 'PUT /api/v1/documents/doc-1/seen');

/** What `GET /inbox/order` answers with these documents open under `tab`. */
const standing = (tab: InboxPlace['tab'], ...ids: string[]) =>
	inboxOf(...ids.map((id) => ({ id, tab })));
const inboxOf = (...places: InboxPlace[]) =>
	({ places, total: places.length }) satisfies components['schemas']['InboxOrderOut'];
/** What `GET /documents/order` answers with these documents in the list. */
const listOf = (...ids: string[]) =>
	({ ids, total: ids.length }) satisfies components['schemas']['DocumentOrderOut'];
/** How often the order of the inbox or of the list was read. */
const read = (api: ReturnType<typeof fakeApi>, of: 'inbox' | 'documents') =>
	calls(api).filter((call) => call.startsWith(`GET /api/v1/${of}/order`)).length;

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
	forgetPipeline();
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
});

describe('a short id', () => {
	it('goes on to the whole id of the document it names', async () => {
		goTo('/ui/documents/9b653410?tab=properties', { id: '9b653410' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({ items: [listedOf({ id: 'doc-1' })], next_cursor: null })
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

	it.each([
		['none', []],
		['two', ['doc-1', 'doc-2']]
	])('shows no document where it names %s', async (_, ids) => {
		goTo('/ui/documents/9b653410', { id: '9b653410' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents': () => ({
				items: ids.map((id) => listedOf({ id })),
				next_cursor: null
			})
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
		]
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
		const second = held();
		serve(() => documentOf(), {
			'GET /api/v1/documents/doc-1': () => notFound('document', 'doc-1'),
			'GET /api/v1/documents/doc-2': second.route
		});
		render(Page);
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		await waitFor(() => expect(second.asked).toBe(1));
		expect(screen.queryByText(m.document_not_found())).toBeNull(); // while doc-2 still loads
	});

	it('steps on to another document while the pages of the one before stand', async () => {
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		const second = held();
		serve(() => documentOf(), {
			...documentRoutes('doc-2', () => documentOf({ id: 'doc-2', title: 'Zweites' })),
			'GET /api/v1/documents/doc-2': second.route
		});
		render(Page);
		const firstPage = () =>
			screen.queryAllByRole('img', { name: m.pdf_page({ current: '1', total: '2' }) });
		await waitFor(() => expect(firstPage()).toHaveLength(1));
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		await waitFor(() => expect(second.asked).toBe(1));
		// While it loads: the frame of the page, not the document before.
		expect(screen.getByRole('heading', { level: 1, name: m.document_generic() })).toBeTruthy();
		expect(screen.queryByRole('heading', { name: 'Stromrechnung' })).toBeNull();
		expect(globalThis.document.title).toBe(`${m.document_generic()} · ${m.app_name()}`);
		second.answer(documentOf({ id: 'doc-2', title: 'Zweites' }));
		expect(await screen.findByRole('heading', { level: 1, name: 'Zweites' })).toBeTruthy();
		await waitFor(() => expect(firstPage()).toHaveLength(1));
	});

	it('steps back from a document not found to the one before', async () => {
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		const again = held();
		serve(() => documentOf(), {
			'GET /api/v1/documents/doc-1': inTurn(() => documentOf(), again.route),
			'GET /api/v1/documents/doc-2': () => notFound('document', 'doc-2')
		});
		render(Page);
		expect(await screen.findByRole('heading', { level: 1, name: 'Stromrechnung' })).toBeTruthy();
		goTo('/ui/documents/doc-2', { id: 'doc-2' });
		expect(await screen.findByText(m.document_not_found())).toBeTruthy();
		goTo('/ui/documents/doc-1', { id: 'doc-1' });
		await waitFor(() => expect(again.asked).toBe(1));
		// While it is read anew: not what was said of the other one.
		expect(screen.queryByText(m.document_not_found())).toBeNull();
		again.answer(documentOf());
		expect(await screen.findByRole('heading', { level: 1, name: 'Stromrechnung' })).toBeTruthy();
	});

	it('asks the facts beside the review and the reading, not after them', async () => {
		const review = held();
		// Read again: it has its text, and so facts to ask.
		const read = documentOf({ lane: 'green', processing: { ...documentOf().processing, run: 2 } });
		const api = serve(() => read, {
			'GET /api/v1/documents/doc-1/review': review.route,
			'GET /api/v1/documents/doc-1/facts': () => factsOf()
		});
		render(Page);
		await waitFor(() => expect(review.asked).toBe(1));
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/documents/doc-1/facts'));
		review.answer(reviewOf({ document: read }));
	});

	it('shows a document whose facts are not there yet', async () => {
		const read = documentOf({ lane: 'green', processing: { ...documentOf().processing, run: 2 } });
		const api = serve(() => read, {
			'GET /api/v1/documents/doc-1/facts': () => problem(409, { detail: 'has no text yet' })
		});
		render(Page);
		expect(await screen.findByRole('heading', { level: 1, name: read.title })).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/documents/doc-1/facts');
	});

	it.each<[string, NodeOutcome, boolean]>([
		['is unsure', 'uncertain', true],
		['failed', 'failed', true],
		['is sure', 'ok', false]
	])('marks the tab of the processing where a step %s: %s, %s', async (_, outcome, marked) => {
		const { processing } = documentOf();
		const nodes = [nodeState('receive'), nodeState('ocr', outcome)];
		serve(() => documentOf({ lane: 'green', processing: { ...processing, nodes } }));
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		expect(screen.queryByText(m.tab_processing_attention()) !== null).toBe(marked);
	});

	it.each([
		['with its event', true],
		['while the event stream is down', false]
	])('reads the document once after an action of the page, %s', async (_, told) => {
		fakeTime();
		const since = { since: '2026-01-08T09:00:00Z', by: null, rule_id: null, rule_version: null };
		let hidden = true;
		const api = serve(() => documentOf({ lane: 'green', hidden: hidden ? since : null }), {
			'DELETE /api/v1/documents/doc-1/hidden': () => {
				hidden = false;
				return noContent();
			}
		});
		render(Page);
		const show = () => screen.queryByRole('button', { name: m.document_unhide() });
		await elapseUntil(() => expect(show()).not.toBeNull());
		await elapse(1000);
		const loads = () => calls(api).filter((call) => call === 'GET /api/v1/documents/doc-1');
		const before = loads().length;
		await fireEvent.click(show()!);
		await elapse(50);
		if (told) emit?.('document.updated', { document_id: 'doc-1' });
		await elapseUntil(() => expect(show()).toBeNull());
		await elapse(10_000);
		expect(loads()).toHaveLength(before + 1);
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
		const trash = trashOf({ trashed_by: null });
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
			'GET /api/v1/inbox/order': () => inboxOf()
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		emit?.('document.deleted', { document_id: 'doc-1' });
		// With the place one stood at in the inbox, where it is known (none here).
		await waitFor(() =>
			expect(goto).toHaveBeenCalledWith('/ui/inbox', { state: { by: OWNER }, persistState: true })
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
		const trash = trashOf({ trashed_by: null });
		let restored = false;
		serve(() => documentOf({ lane: 'green', trash: restored ? null : trash }), {
			...documentRoutes('doc-2', () => held),
			'GET /api/v1/documents/doc-2/review': () =>
				reviewOf({
					document: held,
					open: [
						openNode('receive', 'file in trash', [], {
							outcome: 'failed',
							reasons: [reasonOf('file_in_trash', { id: 'doc-1' })]
						})
					]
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
		// On its way to that one: the old place going is no news.
		emit?.('document.deleted', { document_id: 'doc-2' });
		await tick();
		expect(goto).toHaveBeenCalledOnce();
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

describe('the event of what one deletes for good oneself, come before the answer', () => {
	const red = documentOf({
		id: 'doc-2',
		title: 'Scan Dezember',
		lane: 'red',
		processing: { ...documentOf().processing, status: 'failed' }
	});
	/** doc-2, held red for its file: that lies in the trash as doc-1. */
	const heldForTrash = {
		...documentRoutes('doc-2', () => red),
		'GET /api/v1/documents/doc-2/review': () =>
			reviewOf({
				document: red,
				open: [
					openNode('receive', 'file in trash', [], {
						outcome: 'failed',
						reasons: [reasonOf('file_in_trash', { id: 'doc-1' })]
					})
				]
			}),
		'GET /api/v1/documents/doc-2/original': () => new Response('', { status: 404 })
	};
	const trashed = documentOf({ lane: 'green', trash: trashOf({ trashed_by: null }) });
	const toDocuments = ['/ui/documents', { state: { words: '', by: OWNER }, persistState: true }];

	it.each([
		{
			what: 'an admin deletes it before its time',
			at: 'doc-1',
			name: () => m.trash_purge(),
			call: 'DELETE /api/v1/documents/trash/doc-1',
			answer: () => noContent(),
			leads: toDocuments
		},
		{
			what: 'the upload held red is discarded',
			at: 'doc-2',
			name: () => m.trash_discard(),
			call: 'POST /api/v1/documents/doc-2/discard',
			answer: () => noContent(),
			leads: toDocuments
		},
		{
			what: 'the old one is restored in its place',
			at: 'doc-2',
			name: () => m.trash_restore_old(),
			call: 'POST /api/v1/documents/doc-1/restore',
			answer: () => ({ ...trashed, trash: null }),
			leads: ['/ui/documents/doc-1', { replace: true }]
		}
	])('leads where the answer leads, once, and says nothing of its own: $what', async (given) => {
		signIn('admin', { id: OWNER });
		const news = vi.spyOn(toast, 'info');
		const slow = held();
		goTo(`/ui/documents/${given.at}`, { id: given.at });
		const api = serve(() => trashed, { ...heldForTrash, [given.call]: slow.route });
		render(Page);
		// The banner of the trash or the card of the upload; it comes first.
		const [button] = await screen.findAllByRole('button', { name: given.name() });
		await userEvent.click(button);
		const ask = screen.queryByRole('alertdialog');
		if (ask) await userEvent.click(within(ask).getByRole('button', { name: given.name() }));
		await waitFor(() => expect(slow.asked).toBe(1));
		emit?.('document.deleted', { document_id: given.at });
		await tick();
		expect(goto).not.toHaveBeenCalled();
		slow.answer(given.answer());
		await settled(api);
		expect(vi.mocked(goto).mock.calls).toEqual([given.leads]);
		expect(news).not.toHaveBeenCalled();
	});

	it('is news again once deleting failed', async () => {
		signIn('admin', { id: OWNER });
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		serve(() => trashed, {
			'DELETE /api/v1/documents/trash/doc-1': () => problem(409, { detail: 'is being processed' })
		});
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.trash_purge() }));
		const ask = within(await screen.findByRole('alertdialog'));
		await userEvent.click(ask.getByRole('button', { name: m.trash_purge() }));
		await waitFor(() => expect(failure).toHaveBeenCalled());
		emit?.('document.deleted', { document_id: 'doc-1' });
		await waitFor(() => expect(goto).toHaveBeenCalledOnce());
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
		await elapseUntil(() => expect(seen(api)).toHaveLength(1));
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
		fakeTime();
		goTo('/ui/documents/doc-1?from=inbox&tab=properties', { id: 'doc-1' });
		const inbox = held();
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': inbox.route
		});
		render(Page);
		await elapseUntil(() => screen.getByRole('heading', { level: 1, name: documentOf().title }));
		await elapse(1000);
		expect(seen(api)).toHaveLength(0);
		inbox.answer(standing('new', 'doc-0', 'doc-1'));
		await elapseUntil(() => expect(seen(api)).toHaveLength(1));
		expect(screen.getByText(m.doc_inbox_position({ position: 2, total: 2 }))).toBeTruthy();
	});
});

describe('the inbox a document was opened from', () => {
	const position = (position: number, total: number) =>
		m.doc_inbox_position({ position: formatNumber(position), total: formatNumber(total) });
	/** The routes of further documents, each green. */
	const green = (...ids: string[]) =>
		Object.assign(
			{},
			...ids.map((id) => documentRoutes(id, () => documentOf({ id, lane: 'green' })))
		);

	it('tells how many stand open, those beyond the ones it steps through too', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': () => ({ ...standing('new', 'doc-0', 'doc-1'), total: 1204 })
		});
		render(Page);
		expect(await screen.findByText(position(2, 1204))).toBeTruthy();
	});

	it('is read once for all documents one steps on to', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'yellow' }), {
			...green('doc-2', 'doc-3'),
			'GET /api/v1/documents/doc-1/original': () => new Response('', { status: 404 }),
			'GET /api/v1/inbox/order': () => standing('review', 'doc-1', 'doc-2', 'doc-3')
		});
		render(Page);
		expect(await screen.findByText(position(1, 3))).toBeTruthy();
		for (const [at, id] of ['doc-2', 'doc-3'].entries()) {
			goTo(`/ui/documents/${id}?from=inbox`, { id });
			expect(await screen.findByText(position(at + 2, 3))).toBeTruthy();
			await waitFor(() => expect(calls(api)).toContain(`PUT /api/v1/documents/${id}/seen`));
		}
		await settled();
		expect(read(api, 'inbox')).toBe(1);
	});

	it('lets a new document go once one steps on from it: it is seen', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			...green('doc-2'),
			'GET /api/v1/inbox/order': () => standing('new', 'doc-1', 'doc-2', 'doc-3')
		});
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		await settled();
		expect(screen.getByText(position(1, 3))).toBeTruthy();
		goTo('/ui/documents/doc-2?from=inbox', { id: 'doc-2' });
		expect(await screen.findByText(position(1, 2))).toBeTruthy();
	});

	it('keeps a green document one steps on from while a rule asks for its review', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const asked = documentOf({ lane: 'green', reviews: [ruleReviewOf()] });
		const api = serve(() => asked, {
			...green('doc-2'),
			'GET /api/v1/inbox/order': () => standing('review', 'doc-1', 'doc-2', 'doc-3')
		});
		render(Page);
		await waitFor(() => expect(seen(api)).toHaveLength(1));
		await settled();
		goTo('/ui/documents/doc-2?from=inbox', { id: 'doc-2' });
		expect(await screen.findByText(position(2, 3))).toBeTruthy();
		await settled();
		expect(screen.getByRole('link', { name: m.doc_previous() })).toHaveProperty(
			'href',
			expect.stringMatching(/\/ui\/documents\/doc-1\?from=inbox/)
		);
	});

	it('steps past a document put in the trash elsewhere', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': () => standing('review', 'doc-1', 'doc-2', 'doc-3')
		});
		render(Page);
		expect(await screen.findByText(position(1, 3))).toBeTruthy();
		emit?.('document.trashed', { document_id: 'doc-2' });
		expect(await screen.findByText(position(1, 2))).toBeTruthy();
	});

	it('drops another document once it left, and takes in one that came, read anew', async () => {
		fakeTime(); // the page gathers events for a while (`coalesced`): it passes at once
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		let ids = ['doc-1', 'doc-2', 'doc-3'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': () => standing('review', ...ids)
		});
		render(Page);
		await elapseUntil(() => screen.getByText(position(1, 3)));
		// Someone confirmed doc-2 elsewhere: it turned green.
		ids = ['doc-1', 'doc-3'];
		emit?.('document.lane_changed', { document_id: 'doc-2', old: 'yellow', new: 'green' });
		await elapse(1000);
		expect(screen.getByText(position(1, 2))).toBeTruthy();
		// One it did not name comes in.
		ids = ['doc-1', 'doc-3', 'doc-9'];
		emit?.('document.received', { document_id: 'doc-9' });
		await elapse(1000);
		expect(screen.getByText(position(1, 3))).toBeTruthy();
		expect(read(api, 'inbox')).toBe(3);
		// How far the processing is changes nothing in it.
		emit?.('document.node_completed', { document_id: 'doc-3', node: 'ocr' });
		await elapse(10_000);
		expect(read(api, 'inbox')).toBe(3);
	});

	it('shows the newest answer when an earlier one comes last', async () => {
		fakeTime();
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const slow = held();
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': inTurn(
				() => standing('review', 'doc-1', 'doc-2', 'doc-3'),
				slow.route,
				() => standing('review', 'doc-1', 'doc-3')
			)
		});
		render(Page);
		await elapseUntil(() => screen.getByText(position(1, 3)));
		emit?.('document.updated', { document_id: 'doc-3', fields: ['title'] });
		await elapse(1000);
		emit?.('document.lane_changed', { document_id: 'doc-2', old: 'yellow', new: 'green' });
		await elapse(1000);
		expect(screen.getByText(position(1, 2))).toBeTruthy();
		slow.answer(standing('review', 'doc-1', 'doc-2', 'doc-3'));
		await elapse(1000);
		expect(screen.getByText(position(1, 2))).toBeTruthy();
	});

	it('drops a deleted one without reading it anew', async () => {
		fakeTime();
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': () => standing('review', 'doc-1', 'doc-2')
		});
		render(Page);
		await elapseUntil(() => screen.getByText(position(1, 2)));
		emit?.('document.deleted', { document_id: 'doc-2' });
		await elapse(1000);
		expect(screen.getByText(position(1, 1))).toBeTruthy();
		expect(read(api, 'inbox')).toBe(1);
	});
});

describe('confirming from the inbox', () => {
	it('opens next the document that waits for a decision', async () => {
		goTo('/ui/documents/doc-1?from=inbox', { id: 'doc-1' });
		const { yellow, routes } = waiting();
		const api = serve(() => yellow, {
			...routes,
			'GET /api/v1/inbox/order': () =>
				inboxOf(
					{ id: 'doc-1', tab: 'review' },
					{ id: 'doc-new', tab: 'new' },
					{ id: 'doc-running', tab: 'processing' },
					{ id: 'doc-red', tab: 'intervene' }
				)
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
			'GET /api/v1/inbox/order': () =>
				inboxOf({ id: 'doc-1', tab: 'review' }, { id: 'doc-new', tab: 'new' })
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
				processing: processingOf({ status: 'review' })
			});
		const open = (id: string) => () =>
			reviewOf({ document: yellow(id), open: [openNode('judge', 'Widerspruch')] });
		const api = serve(() => yellow('doc-1'), {
			'GET /api/v1/documents/doc-1/review': open('doc-1'),
			...documentRoutes('doc-2', () => yellow('doc-2')),
			'GET /api/v1/documents/doc-2/review': open('doc-2'),
			'GET /api/v1/inbox/order': () => standing('review', 'doc-1', 'doc-2')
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
	const FACTS = factsOf({
		identifiers: [
			foundOf('customer_number', 'EBeschV', {
				spans: [{ start: 13, end: 20, locations: [] }],
				other_contacts: null
			})
		]
	});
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

	it('shows the newest facts when an earlier answer comes last', async () => {
		fakeTime();
		goTo('/ui/documents/doc-1?tab=content', { id: 'doc-1' });
		const slow = held();
		const customer = (value: string) => ({
			...FACTS,
			identifiers: [{ ...FACTS.identifiers[0], value }]
		});
		serve(parsed, {
			...readable,
			'GET /api/v1/documents/doc-1/facts': inTurn(
				() => FACTS,
				slow.route,
				() => customer('12345')
			)
		});
		render(Page);
		const shown = (name: string) => screen.queryByRole('button', { name: new RegExp(name) });
		await elapseUntil(() => expect(shown('EBeschV')).not.toBeNull());
		// A dialog saved a contact: the facts alone are read; then an event reads the document.
		masterDataDialogs.changed += 1;
		await elapseUntil(() => expect(slow.asked).toBe(1));
		emit?.('document.updated', { document_id: 'doc-1', fields: ['fields'] });
		await elapse(1000);
		expect(shown('12345')).not.toBeNull();
		slow.answer(FACTS);
		await elapse(1000);
		expect([shown('12345') !== null, shown('EBeschV')]).toEqual([true, null]);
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
		const date = checkOf('document_date', {
			evidence: 'EBeschV 4711',
			value: '2026-03-12',
			quote_shows_value: true,
			locations: [{ page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] }]
		});
		serve(dated, {
			...readable,
			'GET /api/v1/documents/doc-1/review': () =>
				reviewOf({ document: dated(), nodes: [nodeReviewOf('fields', [date], { run: 2 })] })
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
			'GET /api/v1/documents/doc-1': () => (down ? problem(500) : parsed())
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

	it('marks a code on its page, and nothing on the document one steps on to', async () => {
		phone.override(true);
		goTo('/ui/documents/doc-1?left=text&right=facts', { id: 'doc-1' });
		const code = {
			format: 'QR Code',
			text: 'BCD',
			places: [{ page: 1, boxes: [{ x: 0.7, y: 0.8, width: 0.1, height: 0.1 }] }],
			giro: null,
			identifiers: [],
			fields: []
		};
		serve(parsed, {
			...documentRoutes('doc-2', () => ({ ...parsed(), id: 'doc-2', title: 'Zweites' })),
			'GET /api/v1/documents/doc-2/facts': () => FACTS,
			'GET /api/v1/documents/doc-2/text': readable['GET /api/v1/documents/doc-1/text'],
			...readable,
			'GET /api/v1/documents/doc-1/facts': () => factsOf({ codes: [code] })
		});
		render(Page);
		const bar = await screen.findByRole('group', { name: m.view_pane() });
		const pressed = (name: string) =>
			within(screen.getByRole('group', { name: m.view_pane() }))
				.getByRole('button', { name })
				.getAttribute('aria-pressed');
		await userEvent.click(within(bar).getByRole('button', { name: m.view_facts() }));
		expect(pressed(m.view_facts())).toBe('true');
		await userEvent.click(await screen.findByRole('button', { name: m.source_jump({ page: 1 }) }));
		// On the pages: the left pane, with the pages in it.
		expect(goto).toHaveBeenLastCalledWith('/ui/documents/doc-1?left=pages&right=facts', {
			replace: true,
			reset: false
		});
		goTo('/ui/documents/doc-1?left=pages&right=facts', { id: 'doc-1' });
		const marks = () => globalThis.document.querySelectorAll('[data-mark]');
		await waitFor(() => expect(marks()).toHaveLength(1));
		await userEvent.click(within(bar).getByRole('button', { name: m.view_facts() }));
		goTo('/ui/documents/doc-2?left=pages&right=facts', { id: 'doc-2' });
		await screen.findByRole('heading', { level: 1, name: 'Zweites' });
		await waitFor(() => expect(screen.getAllByRole('img').length).toBeGreaterThan(0));
		expect(marks()).toHaveLength(0);
		// A phone starts at the left pane again.
		expect(pressed(m.view_pages())).toBe('true');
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

	it('do nothing while the document is read', async () => {
		const second = held();
		serve(() => documentOf({ lane: 'green' }), {
			...documentRoutes('doc-2', () => documentOf({ id: 'doc-2' })),
			'GET /api/v1/documents/doc-2': second.route
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: documentOf().title });
		goTo('/ui/documents/doc-2?tab=properties', { id: 'doc-2' });
		await waitFor(() => expect(second.asked).toBe(1));
		vi.mocked(goto).mockClear();
		await userEvent.keyboard('1');
		expect(goto).not.toHaveBeenCalled();
	});
});

describe('opened by a reader', () => {
	const read = () => documentOf({ lane: 'green', access: 'read' });

	it('asks for nothing the API gives an editor alone', async () => {
		const refused = () => problem(403);
		const api = serve(read, {
			'GET /api/v1/documents/doc-1/review': refused,
			'GET /api/v1/documents/doc-1/reading': refused
		});
		render(Page);
		expect(await screen.findByRole('heading', { level: 1, name: read().title })).toBeTruthy();
		await settled();
		expect(calls(api)).not.toContain('GET /api/v1/documents/doc-1/review');
		expect(calls(api)).not.toContain('GET /api/v1/documents/doc-1/reading');
	});

	it('stays where it is at E, which leads an editor into the form', async () => {
		serve(read);
		render(Page);
		await screen.findByRole('heading', { level: 1, name: read().title });
		await userEvent.keyboard('e');
		await settled();
		expect(goto).not.toHaveBeenCalled();
	});
});

describe('the advice to read it with the vision model', () => {
	const MODEL: Vision = { model: 'qwen-vl', endpoint: 'chat.muster.example', read: 'request' };
	const graph = graphOf({ receive: [], ocr: ['receive'] });
	const poor = (changes: Partial<Document> = {}) =>
		documentOf({
			lane: 'red',
			processing: processingOf({
				status: 'review',
				nodes: graph.map(({ node }) => nodeState(node))
			}),
			...changes
		});

	/** The advice on the page of `document`, whose text recognition found nothing. */
	async function advised(
		document: Document,
		vision: Vision | null = MODEL
	): Promise<HTMLElement | null> {
		serve(() => document, {
			'GET /api/v1/pipeline': () => pipelineOf({ nodes: graph, vision }),
			'GET /api/v1/documents/doc-1/reading': () => ({
				vision: false,
				asked: false,
				pages: [],
				advice: 'no_text'
			})
		});
		render(Page);
		await screen.findByRole('heading', { level: 1, name: document.title });
		await settled();
		return screen.queryByText(m.vision_advice_no_text());
	}

	it('stands above the document of who may change it', async () => {
		expect(await advised(poor())).not.toBeNull();
	});

	it('does not stand where no model is set up', async () => {
		expect(await advised(poor(), null)).toBeNull();
	});

	it('does not stand in the trash, where nothing is read anew', async () => {
		expect(await advised(poor({ trash: trashOf() }))).toBeNull();
	});
});

describe('opened from the document list', () => {
	// Before the list was shown in this tab: `returnTo` keeps it from then on.
	it('knows no neighbours without the list in this tab', async () => {
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }));
		render(Page);
		await screen.findByRole('heading', { level: 1 });
		expect(read(api, 'documents')).toBe(0);
		expect(screen.queryByRole('navigation', { name: m.doc_list_nav() })).toBeNull();
		// Back in the list the focus stands on it, if it is there.
		expect(returnTo.takeDocument()).toEqual({ id: 'doc-1', order: [] });
	});
	it("shows its place among the list's documents, and keeps it once it left the filter", async () => {
		returnTo.rememberDocuments(
			{ pathname: '/ui/documents', search: '?tag=t1&sort=title' },
			{ words: '' }
		);
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		let ids = ['doc-0', 'doc-1', 'doc-2'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/order': () => listOf(...ids)
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		// Back in the list the focus stands on it, or on the nearest of these after it.
		expect(returnTo.takeDocument()).toEqual({ id: 'doc-1', order: ['doc-0', 'doc-1', 'doc-2'] });
		expect(calls(api)).toContain('GET /api/v1/documents/order?tag_id=t1&sort=title');
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByRole('link', { name: m.doc_next() }).getAttribute('href')).toBe(
			'/ui/documents/doc-2?from=list'
		);
		// Saved without the tag: no longer in the list, still between its neighbours.
		ids = ['doc-0', 'doc-2'];
		emit?.('document.updated', { document_id: 'doc-1', fields: ['tags'] });
		await waitFor(() => expect(read(api, 'documents')).toBe(2));
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
	});

	it('keeps the way back and its place on one line on a phone, saying only where it stands', async () => {
		phone.override(true);
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1' }, { words: '' });
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/order': () => listOf('doc-0', 'doc-1', 'doc-2')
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

	it('reads the list once, and steps back to a document that left it meanwhile', async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1' }, { words: '' });
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		let ids = ['doc-1', 'doc-2', 'doc-3'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			...documentRoutes('doc-2', () => documentOf({ id: 'doc-2', lane: 'green' })),
			'GET /api/v1/documents/order': () => listOf(...ids)
		});
		render(Page);
		expect(await screen.findByText(m.doc_list_position({ position: 1, total: 3 }))).toBeTruthy();
		// On to the next one: the list is not read again for it.
		goTo('/ui/documents/doc-2?from=list', { id: 'doc-2' });
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		await waitFor(() => expect(calls(api)).toContain('PUT /api/v1/documents/doc-2/seen'));
		await settled();
		expect(read(api, 'documents')).toBe(1);
		// The one before was saved without the tag.
		ids = ['doc-2', 'doc-3'];
		emit?.('document.updated', { document_id: 'doc-1', fields: ['tags'] });
		await waitFor(() => expect(read(api, 'documents')).toBe(2));
		await settled();
		expect(screen.getByText(m.doc_list_position({ position: 2, total: 3 }))).toBeTruthy();
		const nav = screen.getByRole('navigation', { name: m.doc_list_nav() });
		expect(within(nav).getByRole('link', { name: m.doc_previous() }).getAttribute('href')).toBe(
			'/ui/documents/doc-1?from=list'
		);
	});

	it('takes in a document that came into the list, but asks a search again only for its own', async () => {
		fakeTime();
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		let ids = ['doc-1', 'doc-2'];
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/order': () => listOf(...ids),
			'POST /api/v1/documents/search': () => searchPageOf(ids.map((id) => listedOf({ id })))
		});
		const searched = () =>
			calls(api).filter((call) => call.startsWith('POST /api/v1/documents/search')).length;
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '' }, { words: '' });
		const { unmount } = render(Page);
		await elapseUntil(() => screen.getByText(m.doc_list_position({ position: 1, total: 2 })));
		ids = ['doc-1', 'doc-2', 'doc-9'];
		emit?.('document.received', { document_id: 'doc-9' });
		await elapse(1000);
		expect(screen.getByText(m.doc_list_position({ position: 1, total: 3 }))).toBeTruthy();
		unmount();

		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '' }, { words: 'Strom' });
		render(Page);
		await elapseUntil(() => screen.getByText(m.doc_list_position({ position: 1, total: 3 })));
		emit?.('document.updated', { document_id: 'doc-2', fields: ['title'] });
		await elapse(1000);
		expect(searched()).toBe(1);
		emit?.('document.updated', { document_id: 'doc-1', fields: ['title'] });
		await elapse(1000);
		expect(searched()).toBe(2);
	});

	it('leaves out a document deleted meanwhile, at once', async () => {
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t2' }, { words: '' });
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/documents/order': () => listOf('doc-1', 'doc-2', 'doc-3')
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
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t3' }, { words: '' });
		goTo('/ui/documents/doc-1?from=list', { id: 'doc-1' });
		serve(() => documentOf({ lane: 'green' }), {
			...documentRoutes('doc-3', () => documentOf({ id: 'doc-3', lane: 'green' })),
			'GET /api/v1/documents/doc-2': () => notFound('document', 'doc-2'),
			'GET /api/v1/documents/order': () => listOf('doc-1', 'doc-2', 'doc-3')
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
		// Left out once one stepped on.
		goTo('/ui/documents/doc-3?from=list', { id: 'doc-3' });
		expect(await screen.findByText(m.doc_list_position({ position: 2, total: 2 }))).toBeTruthy();
	});
});

describe('opened by an admin', () => {
	it.each([
		['inbox', 'the inbox'],
		['list', 'the list']
	])('steps through %s of all users while they are included, and only then', async (from) => {
		signIn('admin', { id: OWNER });
		returnTo.rememberDocuments({ pathname: '/ui/documents', search: '?tag=t1' }, { words: '' });
		goTo(`/ui/documents/doc-1?from=${from}`, { id: 'doc-1' });
		const api = serve(() => documentOf({ lane: 'green' }), {
			'GET /api/v1/inbox/order': () => standing('new', 'doc-1'),
			'GET /api/v1/documents/order': () => listOf('doc-1')
		});
		render(Page);
		await followsReach(api);
	});
});
