import { render, screen, waitFor } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { marksAt } from '#lib/document-view.ts';
import { calls, fakeApi, pdf, pdfWorker } from '#lib/testing/api.ts';
import { documentOf, processingOf } from '#lib/testing/documents.ts';
import { nodeState } from '#lib/testing/pipeline.ts';
import { settled } from '#lib/testing/time.ts';
import DocumentPages from './DocumentPages.svelte';

// Each file opens as two pages that are never drawn.
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', () => import('#lib/testing/pdfjs.ts'));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));

let api: ReturnType<typeof fakeApi>;

beforeEach(() => {
	vi.stubGlobal(
		'IntersectionObserver',
		class {
			observe() {}
			unobserve() {}
			disconnect() {}
		}
	);
	api = fakeApi({
		'GET /api/v1/documents/a/original': () => pdf(),
		'GET /api/v1/documents/a/archive': () => pdf(),
		'GET /api/v1/documents/b/archive': () => pdf(),
		...pdfWorker
	});
	vi.stubGlobal('fetch', api);
});

type Changes = Parameters<typeof documentOf>[0];
const MARKS = marksAt([{ page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] }], {
	key: 'total',
	label: 'Total'
});

/** The document while its text is being read, and once it was, at `finished_at`. */
const reading = (more: Changes = {}) =>
	documentOf({
		id: 'a',
		page_count: null,
		processing: processingOf({ status: 'processing' }),
		...more
	});
const read = (finished_at: string, more: Changes = {}) =>
	documentOf({
		id: 'a',
		page_count: 2,
		processing: processingOf({ nodes: [nodeState('ocr', 'ok', 'done', { finished_at })] }),
		...more
	});

const files = () => calls(api).filter((call) => call.includes('/documents/'));
const marked = () => document.querySelectorAll('[data-mark]').length;
const images = () =>
	[...document.querySelectorAll('img')].map((image) => image.getAttribute('src'));
const [ORIGINAL, ARCHIVE] = ['original', 'archive'].map(
	(file) => `GET /api/v1/documents/a/${file}`
);

/** Shows the pages of `first`, and then of what it is given: once each is there. */
async function shown(first: ReturnType<typeof documentOf>) {
	const { rerender } = render(DocumentPages, { document: first, label: 'Pages', marks: MARKS });
	expect(await screen.findAllByRole('img')).toHaveLength(2);
	const view = screen.getByRole('document');
	return {
		view,
		next: async (document: ReturnType<typeof documentOf>) => {
			await rerender({ document });
			await settled();
		}
	};
}

describe('the pages of a document', () => {
	it('are the original until the archive is there, in one view, each file read once', async () => {
		const { view, next } = await shown(reading());
		expect(marked()).toBe(0);
		expect(screen.getByText(new RegExp(m.pages_preview()))).toBeTruthy();
		// The page images come while the text is still being read: the original stays.
		await next(reading({ page_count: 2 }));
		await next(reading({ page_count: 2 }));
		expect([files(), images()]).toEqual([[ORIGINAL], []]);

		await next(read('2026-10-01T10:00:00Z'));
		await waitFor(() => expect(marked()).toBe(1));
		await next(read('2026-10-01T10:00:00Z'));
		expect(files()).toEqual([ORIGINAL, ARCHIVE]);
		expect(screen.queryByText(new RegExp(m.pages_preview()))).toBeNull();
		expect(screen.getByRole('document')).toBe(view);
	});

	it('are the images where they are there before the archive', async () => {
		const { view, next } = await shown(reading({ page_count: 2 }));
		expect(images()).toEqual(['/api/v1/documents/a/pages/1', '/api/v1/documents/a/pages/2']);
		await next(read('2026-10-01T10:00:00Z'));
		await waitFor(() => expect(marked()).toBe(1));
		expect(files()).toEqual([ARCHIVE]);
		expect(screen.getByRole('document')).toBe(view);
	});

	it('stay the archive of before while the text is read anew, until the new one is there', async () => {
		const { view, next } = await shown(read('2026-10-01T10:00:00Z'));
		await waitFor(() => expect(marked()).toBe(1));
		await next(reading({ page_count: 2 }));
		expect([marked(), images()]).toEqual([0, []]);
		expect(screen.getByText(new RegExp(m.pages_preview()))).toBeTruthy();
		await next(read('2026-10-02T10:00:00Z'));
		await waitFor(() => expect(marked()).toBe(1));
		expect(files()).toEqual([ARCHIVE, ARCHIVE]);
		expect(screen.getByRole('document')).toBe(view);
	});

	it('are those of a new version once it came in, in the view of before', async () => {
		const { view, next } = await shown(read('2026-10-01T10:00:00Z'));
		await next(reading({ sha256: 'b'.repeat(64) }));
		expect(files()).toEqual([ARCHIVE, ORIGINAL]);
		expect(screen.getByRole('document')).toBe(view);
		// One that is no PDF has nothing to show before its page images.
		await next(reading({ sha256: 'c'.repeat(64), media_type: 'image/png' }));
		expect(await screen.findByText(m.pdf_missing())).toBeTruthy();
		expect(screen.queryAllByRole('img')).toEqual([]);
	});

	it('of another document start anew', async () => {
		const { view, next } = await shown(read('2026-10-01T10:00:00Z'));
		await next(read('2026-10-01T10:00:00Z', { id: 'b' }));
		await waitFor(() => expect(marked()).toBe(1));
		expect(screen.getByRole('document')).not.toBe(view);
	});
});
