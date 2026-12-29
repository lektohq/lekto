import { render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import StepDetails, { type DetailContext } from './StepDetails.svelte';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { metadataOf, filesOf } from '#lib/testing/documents.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';

type LogEntry = components['schemas']['LogEntry'];

let fetchMock = fakeApi();

const MUSTERVEREIN = '0199a6c4-0000-7000-8000-0000000000c2';
const ERIKA = '0199a6c4-0000-7000-8000-0000000000a1';
const lookup = lookupOf({
	contacts: [{ id: MUSTERVEREIN, name: 'Jugendverein Muster e.V.' }],
	documentTypes: [],
	tags: [],
	spaces: [],
	users: [{ id: ERIKA, username: 'erika', display_name: 'Jane Doe' }]
});

const stored = (pdfa: string | null, size: number) => ({
	size,
	sha256: 'a'.repeat(64),
	metadata: metadataOf({ pdfa, pages: 2 })
});

const context: DetailContext = {
	documentId: 'doc-1',
	latest: { ocr: 2, pages: 1, parse: 2 },
	files: filesOf({
		original_filename: 'payslip.pdf',
		page_count: 2,
		original: stored(null, 373_000),
		archive: stored('2B', 412_000)
	}),
	poor: [2],
	thresholds: { contacts: 0.8 },
	textHref: '/ui/documents/doc-1?left=text&right=form',
	pageHref: (page) => `/ui/documents/doc-1?left=pages&right=form&page=${page}`
};

const entry = (node: string, run: number, output: Record<string, unknown>) =>
	({ node, run, output }) as unknown as LogEntry;

beforeEach(() => {
	const text = () => ({
		text: 'first\n\f\nsecond page',
		offset: 0,
		total_length: 18,
		next_offset: null
	});
	fetchMock = fakeApi({
		'GET /api/v1/documents/doc-1/text': text,
		'GET /api/v1/documents/doc-2/text': text
	});
	vi.stubGlobal('fetch', fetchMock);
});

describe('StepDetails', () => {
	it('shows the text recognition: the files, its notes and how well each page was read', async () => {
		const { container } = render(StepDetails, {
			props: {
				entry: entry('ocr', 2, {
					pdfa: true,
					rgb: true,
					readings: [
						{ page: 1, words: 1, unsure: 0 },
						{ page: 2, words: 300, unsure: 60 }
					]
				}),
				lookup,
				context
			}
		});
		const files = screen.getByRole('group', { name: m.details_files() });
		expect(within(files).getByText('PDF/A-2B')).toBeTruthy();
		expect(within(files).getByText(m.files_original())).toBeTruthy();
		expect(screen.getByText(m.details_rgb())).toBeTruthy();
		expect(screen.getByText(m.details_reading())).toBeTruthy();
		// The poorly read page says so, for the eye and for a screen reader.
		expect(container.textContent).toContain(m.details_poor());
		const bars = screen.getByText(m.details_reading()).closest('figure')!.querySelectorAll('li');
		expect(bars).toHaveLength(2);
		expect(within(bars[0]).getByText(m.details_page_words_one())).toBeTruthy();
		expect(within(bars[1]).getByText(m.details_page_words({ count: '300' }))).toBeTruthy();
		expect(container.querySelector('[title]')).toBeNull();
		// What a bar says on hover, a screen reader reads in it, with the poor reading.
		const tip = await tooltipOf(userEvent.setup(), bars[1]);
		expect(within(bars[1]).getByText(`${tip} (${m.details_poor()})`)).toBeTruthy();
	});

	it('leaves the files out for a reading of an earlier run', () => {
		render(StepDetails, {
			props: {
				entry: entry('ocr', 1, { pdfa: true, readings: [{ page: 1, words: 10, unsure: 0 }] }),
				lookup,
				context
			}
		});
		expect(screen.queryByRole('group', { name: m.details_files() })).toBeNull();
		expect(screen.queryByText(m.details_poor())).toBeNull();
	});

	it('shows the page images, each a way to its page', () => {
		render(StepDetails, { props: { entry: entry('pages', 1, { pages: 2 }), lookup, context } });
		const second = screen.getByRole('link', { name: m.details_page_open({ page: '2' }) });
		expect(second.getAttribute('href')).toBe('/ui/documents/doc-1?left=pages&right=form&page=2');
		expect(second.querySelector('img')?.getAttribute('src')).toBe(
			'/api/v1/documents/doc-1/pages/2'
		);
	});

	it('counts the characters of each page and leads to the text', async () => {
		render(StepDetails, {
			props: {
				entry: entry('parse', 2, { pages: 2, characters: 18 }),
				lookup,
				context
			}
		});
		expect(screen.getByText(/18/)).toBeTruthy();
		expect(await screen.findByText(m.details_characters())).toBeTruthy();
		const second = screen
			.getByText(m.details_page_characters({ page: '2', count: '11' }))
			.closest('li') as HTMLElement;
		expect(await tooltipOf(userEvent.setup(), second)).toBe(
			m.details_page_characters({ page: '2', count: '11' })
		);
		expect(screen.getByRole('link', { name: m.details_text_open() }).getAttribute('href')).toBe(
			context.textHref
		);
	});

	it('counts a text that comes in pieces as a whole, and one too long for that not at all', async () => {
		const text = 'first\n\f\nsecond page';
		const cut = 9;
		const serve = (total_length: number) => {
			fetchMock = fakeApi({
				'GET /api/v1/documents/doc-1/text': (request) => {
					const offset = Number(new URL(request.url).searchParams.get('offset'));
					return offset === 0
						? { text: text.slice(0, cut), offset, total_length, next_offset: cut }
						: { text: text.slice(cut), offset, total_length, next_offset: null };
				}
			});
			vi.stubGlobal('fetch', fetchMock);
			return render(StepDetails, {
				props: { entry: entry('parse', 2, { pages: 2, characters: 18 }), lookup, context }
			});
		};
		const { unmount } = serve(text.length);
		expect(await screen.findByText(m.details_characters())).toBeTruthy();
		expect(screen.getByText(m.details_page_characters({ page: '2', count: '11' }))).toBeTruthy();
		unmount();
		serve(400_001);
		await waitFor(() => expect(fetchMock).toHaveBeenCalled());
		await settled(fetchMock);
		// The first piece says how long it is: the others are not asked for.
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(screen.queryByText(m.details_characters())).toBeNull();
	});

	it('asks for the text once, not again for every change of the processing view', async () => {
		const props = { entry: entry('parse', 2, { pages: 2, characters: 18 }), lookup, context };
		const { rerender } = render(StepDetails, { props });
		expect(await screen.findByText(m.details_characters())).toBeTruthy();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		// The view builds its context anew on every change; the same document asks for nothing.
		await rerender({ ...props, context: { ...context, poor: [1] } });
		await rerender({ ...props, entry: entry('parse', 2, { pages: 2, characters: 18 }) });
		await settled();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		// Another document: its text, and until that is there not the numbers of the one before.
		await rerender({ ...props, context: { ...context, documentId: 'doc-2' } });
		expect(screen.queryByText(m.details_characters())).toBeNull();
		await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
		expect(calls(fetchMock)[1]).toMatch(/^GET \/api\/v1\/documents\/doc-2\/text/);
	});

	it("draws the classifier's classes against its threshold", () => {
		const { container } = render(StepDetails, {
			props: {
				entry: entry('signal_classifier', 2, {
					contacts: [[MUSTERVEREIN, 0.56]],
					document_types: []
				}),
				lookup,
				context
			}
		});
		expect(screen.getByText('Jugendverein Muster e.V.')).toBeTruthy();
		expect(screen.getByText('56%')).toBeTruthy();
		expect(container.textContent).toContain(m.details_threshold({ value: '80%' }));
		expect(screen.getByText(m.details_threshold_hint())).toBeTruthy();
	});

	it('loads no text for an earlier reading', async () => {
		render(StepDetails, {
			props: {
				entry: entry('parse', 1, { pages: 2, characters: 18 }),
				lookup,
				context
			}
		});
		await waitFor(() => expect(screen.getByText(/18/)).toBeTruthy());
		expect(fetchMock).not.toHaveBeenCalled();
		expect(screen.queryByRole('link', { name: m.details_text_open() })).toBeNull();
	});
});
