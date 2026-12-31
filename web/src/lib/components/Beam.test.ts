import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto } from '$app/navigation';
import { fieldLabel } from '#lib/describe.ts';
import { BEAM_REVEAL_WAIT } from '#lib/document-view.ts';
import { kindLabel } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { documentOf, processingOf, reviewOf, openNode, openCheck } from '#lib/testing/documents.ts';
import {
	calls,
	fakeApi,
	held,
	notFound,
	pdf,
	pdfWorker,
	problem,
	type Routes
} from '#lib/testing/api.ts';
import { leaveBeam, openBeam, showPages } from '#lib/beam.svelte.ts';
import { contactOf, documentTypeOf, fieldOf } from '#lib/testing/master-data.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';
import { stepStands } from '#lib/testing/back.ts';
import { session } from '#lib/session.svelte.ts';
import Beam from './Beam.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => import('#lib/testing/pdfjs.ts'));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const LIST = '/ui/documents?tag=t1';
const BOX = { x: 0.1, y: 0.2, width: 0.3, height: 0.02 };
const beam = (index: number) => ({ ids: ['a', 'b'], index, from: 'Dokumente' });
/** Still being read: no archive yet, so the Beam shows the page images. */
const READING = { ...processingOf(), nodes: processingOf().nodes.slice(0, 1) };
let processing = processingOf();

beforeEach(() => {
	vi.stubGlobal(
		'IntersectionObserver',
		class {
			observe() {}
			unobserve() {}
			disconnect() {}
		}
	);
	serve();
});

/** The API with the documents the cases open, `more` before its routes. */
function serve(more: Routes = {}) {
	vi.stubGlobal(
		'fetch',
		fakeApi({
			'GET /api/v1/documents/a': () =>
				documentOf({
					id: 'a',
					title: 'Stromrechnung März',
					contact_id: 'c1',
					document_type_id: 't1',
					document_date: '2026-03-31',
					page_count: 2,
					processing
				}),
			'GET /api/v1/documents/a/archive': () => pdf(),
			...pdfWorker,
			'GET /api/v1/documents/b': () => notFound('document', 'b'),
			'GET /api/v1/contacts/c1': () => contactOf({ id: 'c1', name: 'Stadtwerke' }),
			'GET /api/v1/documents/a/review': () =>
				reviewOf({
					open: [
						openNode('judge', null, [
							openCheck('contact', null, { locations: [{ page: 1, boxes: [BOX] }] }),
							openCheck('field:f1', null, { locations: [{ page: 2, boxes: [BOX] }] })
						])
					]
				}),
			'GET /api/v1/fields': () => [fieldOf({ id: 'f1', name: 'Betrag' })],
			'GET /api/v1/rules/r1/apply/hits/a': () => ({
				hits: [
					{
						value: 'Stadtwerke Musterstadt Süd',
						occurrences: [{ own: false, locations: [{ page: 1, boxes: [BOX] }] }]
					},
					{
						value: 'Nr\\. \\d{4}',
						occurrences: [
							{ own: false, locations: [{ page: 1, boxes: [BOX] }] },
							{ own: false, locations: [{ page: 2, boxes: [BOX] }] }
						]
					}
				]
			}),
			'GET /api/v1/documents/a/places/invoice_number/NDcxMQ': () => ({
				document_id: 'a',
				title: 'Stromrechnung März',
				date: '2026-03-31',
				excerpt: null,
				occurrences: [{ own: true, locations: [{ page: 1, boxes: [BOX] }] }]
			}),
			'GET /api/v1/identifiers/places/iban/REU4OQ': () => ({
				places: [
					{
						document_id: 'a',
						title: 'Stromrechnung März',
						date: '2026-03-31',
						excerpt: null,
						occurrences: [
							{ own: false, locations: [{ page: 1, boxes: [BOX] }] },
							{ own: true, locations: [{ page: 2, boxes: [BOX, BOX] }] }
						]
					}
				]
			}),
			'POST /api/v1/documents/a/search-places': async (request: Request) => {
				const { q } = (await request.json()) as { q: string };
				return q === 'Zahnarzt'
					? { matched: 0, occurrences: [] }
					: {
							matched: 2,
							occurrences: [
								{ own: false, locations: [{ page: 1, boxes: [BOX] }] },
								{ own: true, locations: [{ page: 2, boxes: [BOX] }] }
							]
						};
			},
			'GET /api/v1/document-types/t1': () => documentTypeOf({ id: 't1', name: 'Rechnung' }),
			...more
		})
	);
}

afterEach(() => {
	processing = processingOf();
	session.clear();
	goTo('/ui/inbox');
});

describe('Beam', () => {
	it('shows the parts of an edit before they are stored, with nothing to open', async () => {
		goTo('/ui/documents/a');
		showPages(
			[
				{
					title: 'Teil 1',
					meta: 'S. 1–2 · Neue Fassung',
					pages: [{ src: '/p/1' }, { src: '/p/2' }]
				},
				{ title: 'Teil 2', meta: 'S. 3 · Neues Dokument', pages: [{ src: '/p/3', turn: 90 }] }
			],
			0,
			'PDF bearbeiten'
		);
		testPage.state = vi.mocked(goto).mock.lastCall?.[1]?.state as App.PageState;
		render(Beam);
		const sheet = await screen.findByRole('dialog');
		expect(sheet.textContent).toContain('Teil 1');
		expect(sheet.textContent).toContain('S. 1–2 · Neue Fassung');
		expect(screen.getByText(m.beam_part_position({ current: 1, total: 2 }))).toBeTruthy();
		expect(screen.getAllByRole('img', { name: /1|2/ }).length).toBeGreaterThan(0);
		expect(screen.queryByRole('button', { name: m.beam_open_document() })).toBeNull();
		expect(calls(vi.mocked(fetch))).toEqual([]);
		void leaveBeam(); // the entry it pushed; the next test starts without one
	});

	it('stays closed without a Beam in the history entry', () => {
		goTo(LIST);
		render(Beam);
		expect(screen.queryByRole('dialog')).toBeNull();
	});

	it('closes with the step back itself, which leaves the entry it stands in', async () => {
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		expect(await stepStands()).toBe(true);
	});

	it('gives the focus back to what opened it, closed by a tap beside it too', async () => {
		const opener = document.createElement('button');
		document.body.append(opener);
		onTestFinished(() => opener.remove());
		goTo(LIST);
		render(Beam);
		opener.focus();
		goTo(LIST, {}, { beam: beam(0) });
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(document.activeElement).toBe(sheet));
		vi.mocked(goto).mockClear();
		await userEvent.pointer({
			keys: '[MouseLeft]',
			target: document.querySelector('[data-slot="sheet-overlay"]')!,
			coords: { clientX: 5, clientY: 5 }
		});
		// The tap took the focus out of the sheet, which closes with its entry.
		expect(document.activeElement).toBe(document.body);
		await waitFor(() => expect(goto).toHaveBeenCalledOnce());
		goTo(LIST);
		await left('dialog');
		await waitFor(() => expect(document.activeElement).toBe(opener));
	});

	it('pages no further than the last document', async () => {
		goTo(LIST, {}, { beam: beam(1) });
		render(Beam);
		expect(await screen.findByText(m.beam_position({ current: 2, total: 2 }))).toBeTruthy();
		expect(screen.getByRole('button', { name: m.doc_next() })).toHaveProperty('disabled', true);
		expect(screen.getByRole('button', { name: m.doc_previous() })).toHaveProperty(
			'disabled',
			false
		);
	});

	it('shows the archive PDF as the document view does, once it exists', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/a': () =>
				documentOf({ id: 'a', title: 'Stromrechnung März', page_count: 2 }),
			'GET /api/v1/documents/a/archive': () => pdf(),
			...pdfWorker
		});
		vi.stubGlobal('fetch', api);
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(calls(api)).toContain('GET /api/v1/documents/a/archive'));
		expect(screen.queryAllByRole('img')).toEqual([]);
	});

	it('shows the pages of the document with its head, and pages through the documents', async () => {
		// Still being read: the page images stand in for the archive.
		processing = READING;
		goTo(LIST, {}, { words: 'Strom', beam: beam(0) });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		expect(sheet.textContent).toContain(m.beam_name());
		await waitFor(() => expect(sheet.textContent).toContain('Stadtwerke · Rechnung'));
		expect(sheet.textContent).toContain(m.beam_position({ current: 1, total: 2 }));
		expect(await screen.findAllByRole('img', { name: /1|2/ })).toHaveLength(2);
		// The Beam only shows: for the text it points a screen reader to the document view.
		const pages = within(sheet).getByRole('document');
		const hint = document.getElementById(pages.getAttribute('aria-describedby') ?? '');
		expect(hint?.textContent).toBe(m.pages_text_hint_beam());
		expect([...sheet.querySelectorAll('img')].map((image) => image.getAttribute('src'))).toEqual([
			'/api/v1/documents/a/pages/1',
			'/api/v1/documents/a/pages/2'
		]);
		expect(screen.getByRole('button', { name: m.doc_previous() })).toHaveProperty('disabled', true);
		// The next one in the same history entry, the words kept.
		await userEvent.click(screen.getByRole('button', { name: m.doc_next() }));
		expect(goto).toHaveBeenLastCalledWith('http://lekto/ui/documents?tag=t1', {
			shallow: true,
			replace: true,
			state: { words: 'Strom', beam: beam(1) },
			persistState: true
		});
		// The arrow keys do the same.
		await fireEvent.keyDown(sheet, { key: 'ArrowRight' });
		expect(goto).toHaveBeenCalledTimes(2);
	});

	it('opens the document with the way back to the place', async () => {
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await userEvent.click(screen.getByRole('button', { name: m.beam_open_document() }));
		expect(goto).toHaveBeenLastCalledWith('/ui/documents/a', {
			state: { from: { label: 'Dokumente' } },
			persistState: true
		});
	});

	it('leaves the entry it opened in before it opens the document, so the way back finds it closed', async () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		goTo(LIST);
		openBeam(['a', 'b'], 'a', 'Dokumente');
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		vi.mocked(goto).mockClear();
		await userEvent.click(screen.getByRole('button', { name: m.beam_open_document() }));
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		expect(goto).not.toHaveBeenCalled();
		// The browser arrives at the place, then the jump leads on, in an entry of its own.
		testPage.state = {};
		window.dispatchEvent(new PopStateEvent('popstate'));
		await left('dialog', 'Stromrechnung März');
		expect(vi.mocked(goto).mock.calls).toEqual([
			['/ui/documents/a', { state: { from: { label: 'Dokumente' } }, persistState: true }]
		]);
	});

	it("opens a document of the document list with the list's neighbours", async () => {
		goTo(LIST, {}, { beam: { ...beam(0), origin: 'list' } });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await userEvent.click(screen.getByRole('button', { name: m.beam_open_document() }));
		expect(vi.mocked(goto).mock.lastCall?.[0]).toBe('/ui/documents/a?from=list');
	});

	it('opens a document of the inbox there, with its neighbours', async () => {
		goTo('/ui/inbox', {}, { beam: { ...beam(0), from: 'Eingang', origin: 'inbox' } });
		render(Beam);
		await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await userEvent.click(screen.getByRole('button', { name: m.beam_open_document() }));
		expect(goto).toHaveBeenLastCalledWith('/ui/documents/a?from=inbox', {
			state: { from: { label: 'Eingang' } },
			persistState: true
		});
	});

	it('does not open on what someone else left in the history: neither documents nor words', async () => {
		signIn('user', { id: 'u2' });
		const asked = vi.mocked(fetch) as ReturnType<typeof fakeApi>;
		const source = { kind: 'search', words: 'Strom Rechnung' } as const;
		goTo(LIST, {}, { beam: { ...beam(0), source }, by: 'u1' });
		render(Beam);
		await settled(asked);
		expect(screen.queryByRole('dialog')).toBeNull();
		expect(calls(asked)).toEqual([]);
		// Their own opens.
		goTo(LIST, {}, { beam: beam(0), by: 'u2' });
		expect(await screen.findByRole('dialog', { name: 'Stromrechnung März' })).toBeTruthy();
	});

	it('closes when its document is gone, and says so', async () => {
		const info = vi.spyOn(toast, 'info');
		goTo(LIST, {}, { words: 'Strom', beam: beam(1) });
		render(Beam);
		await waitFor(() => expect(info).toHaveBeenCalledWith(m.beam_gone()));
		// Restored by a reload, not pushed by this page: the entry loses the Beam, keeps the rest.
		expect(goto).toHaveBeenLastCalledWith('http://lekto/ui/documents?tag=t1', {
			shallow: true,
			replace: true,
			state: { words: 'Strom' },
			persistState: true
		});
	});

	it('says why its document could not be read', async () => {
		serve({ 'GET /api/v1/documents/a': () => problem(500, { detail: 'boom' }) });
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		const sheet = await screen.findByRole('dialog');
		await waitFor(() => expect(sheet.textContent).toContain('boom'));
	});

	/** The second document, with a contact of its own. */
	const second: Routes = {
		'GET /api/v1/documents/b': () =>
			documentOf({ id: 'b', title: 'Wasser', contact_id: 'c2', processing: READING }),
		'GET /api/v1/contacts/c2': () => contactOf({ id: 'c2', name: 'Wasserwerk' })
	};

	it('keeps quiet about a document it has moved on from', async () => {
		const first = held();
		serve({ ...second, 'GET /api/v1/documents/a': first.route });
		goTo(LIST, {}, { beam: beam(0) });
		const { rerender } = render(Beam);
		await waitFor(() => expect(first.asked).toBe(1));
		goTo(LIST, {}, { beam: beam(1) });
		const sheet = await screen.findByRole('dialog', { name: 'Wasser' });
		first.answer(problem(500, { detail: 'boom' }));
		await settled();
		expect(sheet.textContent).not.toContain('boom');
		await rerender({});
	});

	it('keeps the names of its document when those of the one before come late', async () => {
		processing = READING;
		const contact = held();
		serve({ ...second, 'GET /api/v1/contacts/c1': contact.route });
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		await waitFor(() => expect(contact.asked).toBe(1));
		goTo(LIST, {}, { beam: beam(1) });
		const sheet = await screen.findByRole('dialog', { name: 'Wasser' });
		await waitFor(() => expect(sheet.textContent).toContain('Wasserwerk'));
		contact.answer(contactOf({ id: 'c1', name: 'Stadtwerke' }));
		await settled();
		expect(sheet.textContent).toContain('Wasserwerk');
	});

	it('asks anew what to mark once it was closed', async () => {
		const source = { kind: 'search', words: 'Strom Rechnung' } as const;
		goTo(LIST, {}, { beam: { ...beam(0), source } });
		render(Beam);
		const asked = vi.mocked(fetch) as ReturnType<typeof fakeApi>;
		const searches = () =>
			calls(asked).filter((call) => call === 'POST /api/v1/documents/a/search-places');
		await waitFor(() => expect(searches()).toHaveLength(1));
		await settled(asked);
		goTo(LIST);
		await left('dialog');
		goTo(LIST, {}, { beam: { ...beam(0), source } });
		await waitFor(() => expect(searches()).toHaveLength(2));
	});

	it('leaves ← → to the pages, to fields and to the keys of the browser', async () => {
		processing = READING;
		goTo(LIST, {}, { beam: beam(0) });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		const pages = await within(sheet).findByRole('document');
		vi.mocked(goto).mockClear();
		await fireEvent.keyDown(pages, { key: 'ArrowRight' });
		for (const modifier of ['altKey', 'ctrlKey', 'metaKey']) {
			await fireEvent.keyDown(sheet, { key: 'ArrowRight', [modifier]: true });
		}
		expect(goto).not.toHaveBeenCalled();
		await fireEvent.keyDown(sheet, { key: 'ArrowRight' });
		expect(goto).toHaveBeenCalledOnce();
	});

	it('closes where the parts of an edit are gone', async () => {
		goTo(LIST, {}, { beam: { ids: [], parts: 'parts-gone', index: 0, from: 'PDF bearbeiten' } });
		render(Beam);
		await waitFor(() =>
			expect(goto).toHaveBeenLastCalledWith('http://lekto/ui/documents?tag=t1', {
				shallow: true,
				replace: true,
				state: {},
				persistState: true
			})
		);
	});

	it('marks each place of its source, the own one with its kind and a halo', async () => {
		goTo(
			LIST,
			{},
			{
				beam: {
					...beam(0),
					source: { kind: 'places', identifier: 'iban', ref: 'REU4OQ' }
				}
			}
		);
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		expect(sheet.textContent).toContain(m.beam_place_position({ current: 1, total: 2 }));
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(3));
		expect(sheet.querySelectorAll('[data-pinned]')).toHaveLength(2);
		// The kind stands once, at the own place.
		expect(sheet.textContent?.match(/IBAN/g)).toHaveLength(1);
	});

	it('marks from the inbox the quotes of the fields that keep a document there', async () => {
		goTo(
			'/ui/inbox',
			{},
			{
				beam: { ...beam(0), from: 'Eingang', origin: 'inbox', source: { kind: 'review' } }
			}
		);
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(2));
		expect(sheet.textContent).toContain(fieldLabel('contact', null));
		expect(sheet.textContent).toContain('Betrag');
		expect(sheet.querySelectorAll('[data-pinned]')).toHaveLength(1);
		// It pages through the documents, not through places.
		expect(sheet.textContent).toContain(m.beam_position({ current: 1, total: 2 }));
	});

	it('marks what it knows when the names of the fields cannot be read', async () => {
		serve({ 'GET /api/v1/fields': () => problem(500) });
		goTo('/ui/inbox', {}, { beam: { ...beam(0), from: 'Eingang', source: { kind: 'review' } } });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(2));
		expect(sheet.textContent).toContain(fieldLabel('contact', null));
		// Nor the reference the API names the other by.
		expect(sheet.textContent).not.toContain('field:f1');
	});

	it('names a mark once the names are read, and does not scroll there again', async () => {
		fakeTime(); // the Beam waits a moment before it scrolls to a mark
		const names = held();
		serve({ 'GET /api/v1/fields': names.route });
		// The pages are taller than the sheet.
		vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockReturnValue(2000);
		const scroll = vi.fn();
		Element.prototype.scrollBy = scroll;
		onTestFinished(() => {
			delete (Element.prototype as Partial<Element>).scrollBy;
		});
		goTo('/ui/inbox', {}, { beam: { ...beam(0), from: 'Eingang', source: { kind: 'review' } } });
		render(Beam);
		const sheet = await elapseUntil(() =>
			screen.getByRole('dialog', { name: 'Stromrechnung März' })
		);
		await elapseUntil(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(2));
		await elapse(BEAM_REVEAL_WAIT);
		expect(scroll).toHaveBeenCalledOnce();
		names.answer([fieldOf({ id: 'f1', name: 'Betrag' })]);
		await elapse(BEAM_REVEAL_WAIT);
		expect(sheet.textContent).toContain('Betrag');
		await elapse(BEAM_REVEAL_WAIT);
		expect(scroll).toHaveBeenCalledOnce();
	});

	it('marks nothing on the page images: the places belong to the archive', async () => {
		processing = READING;
		goTo(
			'/ui/inbox',
			{},
			{
				beam: { ...beam(0), from: 'Eingang', origin: 'inbox', source: { kind: 'review' } }
			}
		);
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		expect(await screen.findAllByRole('img')).toHaveLength(2);
		expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(0);
	});

	describe('paging from one document to another', () => {
		const FACT = { kind: 'fact', identifier: 'invoice_number', ref: 'NDcxMQ' } as const;
		const marked = (index: number) => ({ beam: { ...beam(index), source: FACT } });
		const place = (id: string) => () => ({
			document_id: id,
			title: id,
			date: '2026-03-31',
			excerpt: null,
			occurrences: [{ own: true, locations: [{ page: 1, boxes: [BOX] }] }]
		});
		/** Documents a and b with their archives; each read of a document waits for `hold`. */
		function serveTwo(
			hold: (id: string, read: number) => Promise<void> | undefined = () => undefined
		) {
			const reads = new Map<string, number>();
			const read = (id: string, title: string) => async () => {
				const count = (reads.get(id) ?? 0) + 1;
				reads.set(id, count);
				await hold(id, count);
				return documentOf({ id, title, page_count: 2 });
			};
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'GET /api/v1/documents/a': read('a', 'Erstes'),
					'GET /api/v1/documents/b': read('b', 'Zweites'),
					'GET /api/v1/documents/a/archive': () => pdf(),
					...pdfWorker,
					'GET /api/v1/documents/b/archive': () => pdf(),
					'GET /api/v1/documents/a/places/invoice_number/NDcxMQ': place('a'),
					'GET /api/v1/documents/b/places/invoice_number/NDcxMQ': place('b')
				})
			);
		}
		const pinned = (sheet: HTMLElement) => sheet.querySelectorAll('[data-pinned]');

		it('pages on while the pages of the one before stand, and marks the next one', async () => {
			let answer: (() => void) | null = null;
			serveTwo((id) =>
				id === 'b' ? new Promise<void>((resolve) => (answer = resolve)) : undefined
			);
			goTo(LIST, {}, marked(0));
			render(Beam);
			const sheet = await screen.findByRole('dialog', { name: 'Erstes' });
			await waitFor(() => expect(pinned(sheet)).toHaveLength(1));
			goTo(LIST, {}, marked(1));
			await waitFor(() => expect(answer).not.toBeNull());
			// While it is read: loading, no title, nothing to open.
			expect(screen.getByRole('dialog', { name: '…' })).toBeTruthy();
			expect(within(sheet).getByRole('status').textContent).toBe(m.loading());
			expect(screen.getByRole('button', { name: m.beam_open_document() })).toHaveProperty(
				'disabled',
				true
			);
			answer!();
			expect(await screen.findByRole('dialog', { name: 'Zweites' })).toBeTruthy();
			await waitFor(() => expect(pinned(sheet)).toHaveLength(1));
		});

		it('shows the document it still holds at once on the way back', async () => {
			let again: (() => void) | null = null;
			serveTwo((id, read) =>
				id === 'b'
					? new Promise<void>(() => {})
					: read > 1
						? new Promise<void>((resolve) => (again = resolve))
						: undefined
			);
			goTo(LIST, {}, marked(0));
			render(Beam);
			const sheet = await screen.findByRole('dialog', { name: 'Erstes' });
			await waitFor(() => expect(pinned(sheet)).toHaveLength(1));
			goTo(LIST, {}, marked(1));
			expect(await screen.findByRole('dialog', { name: '…' })).toBeTruthy();
			goTo(LIST, {}, marked(0));
			await waitFor(() => expect(again).not.toBeNull());
			// Read anew, and shown meanwhile.
			expect(screen.getByRole('dialog', { name: 'Erstes' })).toBeTruthy();
			expect(screen.getByRole('button', { name: m.beam_open_document() })).toHaveProperty(
				'disabled',
				false
			);
			await waitFor(() => expect(pinned(sheet)).toHaveLength(1));
			again!();
		});

		it('asks the document anew when opened again, and shows it once it is read', async () => {
			let again: (() => void) | null = null;
			serveTwo((_, read) =>
				read > 1 ? new Promise<void>((resolve) => (again = resolve)) : undefined
			);
			goTo(LIST, {}, marked(0));
			render(Beam);
			await screen.findByRole('dialog', { name: 'Erstes' });
			goTo(LIST);
			await left('dialog');
			goTo(LIST, {}, marked(0));
			await waitFor(() => expect(again).not.toBeNull());
			expect(await screen.findByRole('dialog', { name: '…' })).toBeTruthy();
			again!();
			expect(await screen.findByRole('dialog', { name: 'Erstes' })).toBeTruthy();
		});
	});

	it('marks a value in each document it pages through', async () => {
		goTo(
			LIST,
			{},
			{
				beam: {
					...beam(0),
					source: { kind: 'fact', identifier: 'invoice_number', ref: 'NDcxMQ' }
				}
			}
		);
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-pinned]')).toHaveLength(1));
		expect(sheet.textContent).toContain(kindLabel('invoice_number'));
		expect(sheet.textContent).toContain(m.beam_position({ current: 1, total: 2 }));
	});

	it('marks where the words of a search stand, the best with a halo, the words in the body', async () => {
		const source = { kind: 'search', words: 'Strom Rechnung' } as const;
		goTo(LIST, {}, { beam: { ...beam(0), source } });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(2));
		expect(sheet.querySelectorAll('[data-pinned]')).toHaveLength(1);
		expect(sheet.textContent).not.toContain(m.beam_meaning_only());
		const sent = calls(vi.mocked(fetch) as ReturnType<typeof fakeApi>);
		expect(sent).toContain('POST /api/v1/documents/a/search-places');
		expect(sent.join(' ')).not.toContain('Strom');
	});

	it('says that the meaning alone found a hit whose words are not in its text', async () => {
		goTo(LIST, {}, { beam: { ...beam(0), source: { kind: 'search', words: 'Zahnarzt' } } });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		expect(await screen.findByText(m.beam_meaning_only())).toBeTruthy();
		expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(0);
	});

	it('marks the same document anew for another source', async () => {
		// The Beam lives across all pages: the same document, opened again for another search,
		// a rule or the inbox, marks the places of that one.
		goTo(LIST, {}, { beam: { ...beam(0), source: { kind: 'search', words: 'Strom Rechnung' } } });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(2));

		goTo(LIST, {}, { beam: { ...beam(0), source: { kind: 'search', words: 'Zahnarzt' } } });
		expect(await screen.findByText(m.beam_meaning_only())).toBeTruthy();
		await waitFor(() =>
			expect(
				screen
					.getByRole('dialog', { name: 'Stromrechnung März' })
					.querySelectorAll('[data-mark="found"]')
			).toHaveLength(0)
		);

		goTo('/ui/rules/r1/apply', {}, { beam: { ...beam(0), source: { kind: 'rule', rule: 'r1' } } });
		await waitFor(() =>
			expect(
				screen
					.getByRole('dialog', { name: 'Stromrechnung März' })
					.querySelectorAll('[data-mark="found"]')
			).toHaveLength(3)
		);
		expect(screen.queryByText(m.beam_meaning_only())).toBeNull();
	});

	it('marks where the text conditions of a rule hit, each labelled once', async () => {
		goTo('/ui/rules/r1/apply', {}, { beam: { ...beam(0), source: { kind: 'rule', rule: 'r1' } } });
		render(Beam);
		const sheet = await screen.findByRole('dialog', { name: 'Stromrechnung März' });
		await waitFor(() => expect(sheet.querySelectorAll('[data-mark="found"]')).toHaveLength(3));
		expect(sheet.textContent).toContain('Stadtwerke Musterstadt …');
		// The second condition hits on two places, its words above the first.
		expect(sheet.textContent?.split('Nr\\. \\d{4}')).toHaveLength(2);
		expect(sheet.querySelectorAll('[data-pinned]')).toHaveLength(1);
	});
});
