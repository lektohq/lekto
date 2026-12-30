import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import type { ComponentProps } from 'svelte';
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import { BASE } from '#lib/base.ts';
import { formatPercent } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { marksAt } from '#lib/document-view.ts';
import { pdfjsAssets } from '../../../vite-pdfjs.js';
import PdfViewer from './PdfViewer.svelte';
import {
	type Route,
	type Routes,
	calls,
	fakeApi,
	held,
	inTurn,
	offline,
	pdfWorker,
	problem
} from '#lib/testing/api.ts';
import { updated } from '#lib/testing/app-state.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

// pdf.js replaced: the test watches only how a document is opened and dropped.
const pdfjs = vi.hoisted(() => ({ getDocument: vi.fn() }));
vi.mock('pdfjs-dist/legacy/build/pdf.mjs', async () => ({
	...(await import('#lib/testing/pdfjs.ts')),
	getDocument: pdfjs.getDocument
}));
vi.mock('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }));

function task() {
	const { promise, resolve } = Promise.withResolvers<{ numPages: number }>();
	return {
		promise,
		destroy: vi.fn(async () => {}),
		open: () => resolve({ numPages: 0 })
	};
}

const SOURCES = ['/api/v1/documents/d1/archive'];

/** The API whose archived file of the document is `answer`, and what else is asked for. */
function serve(answer: Route, more: Routes = {}) {
	const api = fakeApi({ 'GET /api/v1/documents/d1/archive': answer, ...pdfWorker, ...more });
	vi.stubGlobal('fetch', api);
	return api;
}
const bytes = () => new Response(new Uint8Array([1, 2, 3]));

/** The files the build serves under `pdfjs/` (`vite-pdfjs.js`). */
function servedFiles(): string[] {
	const files: string[] = [];
	const plugin = pdfjsAssets() as unknown as {
		generateBundle(this: { emitFile(file: { fileName: string }): void }): void;
	};
	plugin.generateBundle.call({ emitFile: ({ fileName }) => files.push(`${BASE}/${fileName}`) });
	return files;
}

beforeEach(() => {
	pdfjs.getDocument.mockReset();
});

describe('PdfViewer', () => {
	it('opens no document when the viewer closed while the file was on its way', async () => {
		const download = held();
		serve(download.route);
		const { unmount } = render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		await waitFor(() => expect(download.asked).toBe(1));
		unmount();
		download.answer(bytes());
		await settled();
		expect(pdfjs.getDocument).not.toHaveBeenCalled();
	});

	it('drops a document that finished opening after the viewer closed', async () => {
		serve(bytes);
		const loading = task();
		pdfjs.getDocument.mockReturnValue(loading);
		const { unmount } = render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		await waitFor(() => expect(pdfjs.getDocument).toHaveBeenCalledOnce());
		unmount();
		loading.open();
		await settled();
		expect(loading.destroy).toHaveBeenCalled();
	});

	it('hands pdf.js the CMYK profile with the decoders, fonts and maps, each one served', async () => {
		serve(bytes);
		pdfjs.getDocument.mockReturnValue(task());
		render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		await waitFor(() => expect(pdfjs.getDocument).toHaveBeenCalledOnce());
		const options = pdfjs.getDocument.mock.calls[0][0] as Record<string, unknown>;
		expect(options.iccUrl).toBe(`${BASE}/pdfjs/iccs/`);
		const served = servedFiles();
		expect(served).toContain(`${BASE}/pdfjs/iccs/CGATS001Compat-v2-micro.icc`);
		const urls = Object.entries(options).filter(([key]) => key.endsWith('Url'));
		expect(urls).toHaveLength(4);
		for (const [key, url] of urls) {
			expect(
				served.some((file) => file.startsWith(url as string)),
				key
			).toBe(true);
		}
	});

	it('says in the reader’s language that a file cannot be shown, and reads it again on request', async () => {
		const fetchMock = serve(bytes);
		const destroy = vi.fn(async () => {});
		// What pdf.js says of a file that is no PDF.
		pdfjs.getDocument.mockReturnValue({
			promise: Promise.reject(new Error('Invalid PDF structure.')),
			destroy
		});
		render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		expect(await screen.findByText(m.pdf_unreadable())).toBeTruthy();
		expect(screen.queryByText(/Invalid PDF structure/)).toBeNull();
		// What was opened of it is given back at once.
		expect(destroy).toHaveBeenCalledOnce();
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		await waitFor(() =>
			expect(calls(fetchMock).filter((call) => call.endsWith('/archive'))).toHaveLength(2)
		);
	});

	it('says that the server is not reached as everywhere, and that no file is there', async () => {
		serve(offline);
		const lost = render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		expect(await screen.findByText(m.error_network())).toBeTruthy();
		expect(screen.queryByText(/Failed to fetch/)).toBeNull();
		lost.unmount();
		serve(() => new Response(null, { status: 404 }));
		render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		expect(await screen.findByText(m.pdf_missing())).toBeTruthy();
	});

	it('takes the original where no archived file is, and none where the server fails', async () => {
		const both = [...SOURCES, '/api/v1/documents/d1/original'];
		const original = { 'GET /api/v1/documents/d1/original': bytes };
		pdfjs.getDocument.mockReturnValue(task());
		const onsource = vi.fn();
		serve(() => problem(404), original);
		const shown = render(PdfViewer, { sources: both, label: 'PDF', onsource });
		await waitFor(() => expect(pdfjs.getDocument).toHaveBeenCalledOnce());
		expect(onsource.mock.calls).toEqual([['/api/v1/documents/d1/original']]);
		shown.unmount();

		const api = serve(() => problem(500, { detail: 'boom' }), original);
		render(PdfViewer, { sources: both, label: 'PDF', onsource });
		expect(await screen.findByText('boom')).toBeTruthy();
		expect(calls(api)).not.toContain('GET /api/v1/documents/d1/original');
		expect(onsource).toHaveBeenCalledOnce();
	});

	it('hands pdf.js its worker only once it is there: pdf.js would not ask for it again', async () => {
		serve(bytes, { 'GET /worker.js': inTurn(offline, () => new Response('')) });
		pdfjs.getDocument.mockReturnValue(task());
		render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		expect(await screen.findByText(m.error_network())).toBeTruthy();
		expect(pdfjs.getDocument).not.toHaveBeenCalled();
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(pdfjs.getDocument).toHaveBeenCalledOnce());
	});

	it('offers to load the app anew where an update took pdf.js away', async () => {
		vi.spyOn(updated, 'check').mockResolvedValue(true);
		serve(bytes, { 'GET /worker.js': () => new Response(null, { status: 404 }) });
		render(PdfViewer, { sources: SOURCES, label: 'PDF' });
		expect(await screen.findByText(m.part_gone())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.app_update_reload() })).toBeTruthy();
	});
});

describe('the pages of a file', () => {
	/** How wide a page stands in the window, which jsdom does not lay out. */
	let width: number;
	/** What the viewer hears of its pages, once it watches them. */
	let seen: ((entries: { target: Element; isIntersecting: boolean }[]) => void) | null;

	beforeEach(() => {
		width = 800;
		seen = null;
		vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(() => width);
		vi.stubGlobal(
			'IntersectionObserver',
			class {
				constructor(heard: NonNullable<typeof seen>) {
					seen = heard;
				}
				observe() {}
				unobserve() {}
				disconnect() {}
			}
		);
		// Zooming looks for the page under the pointer.
		document.elementFromPoint ??= () => null;
		vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
			drawImage: () => {}
		} as unknown as null);
		serve(bytes);
	});

	/** Says of a page whether it is near the view, as the browser does once the viewer watches. */
	async function move(number: number, near: boolean) {
		if (!seen) await elapseUntil(() => expect(seen).toBeTruthy());
		seen!([{ target: screen.getAllByRole('img')[number - 1], isIntersecting: near }]);
	}

	/** A page as pdf.js hands it out: its size in points, and its drawings with their pixels, each
	 * answered by the test. */
	function paper(width: number, height: number) {
		const drawings: {
			pixels: [number, number];
			done: () => void;
			fail: (error: Error) => void;
			cancel: Mock;
		}[] = [];
		return {
			drawings,
			getViewport: ({ scale }: { scale: number }) => ({
				width: width * scale,
				height: height * scale
			}),
			render: ({ canvas }: { canvas: HTMLCanvasElement }) => {
				const { promise, resolve, reject } = Promise.withResolvers<void>();
				const cancel = vi.fn(() => reject(new Error('Rendering cancelled')));
				const pixels: [number, number] = [canvas.width, canvas.height];
				drawings.push({ pixels, done: resolve, fail: reject, cancel });
				return { promise, cancel };
			}
		};
	}

	/** A file of these pages as pdf.js opens it; null for one that it cannot read. */
	const file = (...pages: (ReturnType<typeof paper> | null)[]) => ({
		promise: Promise.resolve({
			numPages: pages.length,
			getPage: async (number: number) => {
				const page = pages[number - 1];
				if (!page) throw new Error('Page dictionary kids object is not an array.');
				return page;
			}
		}),
		destroy: vi.fn(async () => {})
	});

	/** Shows a file of these pages. */
	function show(...pages: (ReturnType<typeof paper> | null)[]) {
		pdfjs.getDocument.mockReturnValue(file(...pages));
		return render(PdfViewer, { sources: SOURCES, label: 'PDF' });
	}

	/** Zooms in, which leaves each page `wide`. */
	const zoomed = (wide: number) => {
		width = wide;
		return userEvent.click(screen.getByRole('button', { name: m.pdf_zoom_in() }));
	};
	const names = () => screen.getAllByRole('img').map((page) => page.getAttribute('aria-label'));
	const sizes = () =>
		screen.getAllByRole('img').map((page) => [page.style.width, page.style.height]);
	const whole = (current: string, total: string) => m.pdf_page({ current, total });
	const missing = (current: string, total: string) => m.pdf_page_unreadable({ current, total });

	it('stand beside one that cannot be read, which says so, as large as the one before it', async () => {
		show(paper(600, 800), null, paper(800, 600));
		expect(await screen.findByText(missing('2', '3'))).toBeTruthy();
		expect(names()).toEqual([whole('1', '3'), missing('2', '3'), whole('3', '3')]);
		const [first, second, third] = sizes();
		expect(second).toEqual(first);
		expect(second).not.toEqual(third);
		expect(screen.queryByText(m.pdf_unreadable())).toBeNull();
	});

	it('count their zoom against the size the paper has, which pdf.js says in points', async () => {
		show(paper(600, 800));
		// Two pages beside each other; 600 pt are 800 px.
		const percent = formatPercent((800 - 1) / 2 / 800);
		expect(
			await screen.findByRole('button', { name: m.pdf_zoom_reset_at({ percent }) })
		).toBeTruthy();
	});

	it('take the size of the first one read where those before it cannot be read', async () => {
		show(null, null, paper(800, 600));
		expect(await screen.findByText(missing('1', '3'))).toBeTruthy();
		const [first, second, third] = sizes();
		expect([first, second]).toEqual([third, third]);
	});

	it('are no file to show where none can be read', async () => {
		show(null, null);
		expect(await screen.findByText(m.pdf_unreadable())).toBeTruthy();
		expect(screen.queryAllByRole('img')).toEqual([]);
	});

	it('say of one that could not be drawn that it is missing, until a drawing succeeds', async () => {
		const second = paper(600, 800);
		show(paper(600, 800), second);
		await screen.findAllByRole('img');
		await move(2, true);
		await waitFor(() => expect(second.drawings).toHaveLength(1));
		second.drawings[0].fail(new Error('Unknown font.'));
		expect(await screen.findByText(missing('2', '2'))).toBeTruthy();
		expect(names()).toEqual([whole('1', '2'), missing('2', '2')]);
		await move(2, false);
		await move(2, true);
		await waitFor(() => expect(second.drawings).toHaveLength(2));
		second.drawings[1].done();
		await waitFor(() => expect(names()).toEqual([whole('1', '2'), whole('2', '2')]));
	});

	it('are not missing while a new size draws them anew, nor where only that fails', async () => {
		const page = paper(600, 800);
		show(page);
		await screen.findAllByRole('img');
		await move(1, true);
		await waitFor(() => expect(page.drawings).toHaveLength(1));
		await zoomed(1000);
		await waitFor(() => expect(page.drawings).toHaveLength(2));
		expect(page.drawings[0].cancel).toHaveBeenCalled();
		await settled();
		expect(names()).toEqual([whole('1', '1')]);
		page.drawings[1].done();
		await zoomed(1200);
		await waitFor(() => expect(page.drawings).toHaveLength(3));
		page.drawings[2].fail(new Error('Out of memory.'));
		await settled();
		expect(names()).toEqual([whole('1', '1')]);
	});

	/** The canvases of the pages, by their pixels. */
	const canvases = () =>
		[...document.querySelectorAll('canvas')].map(({ width, height }) => [width, height]);

	it('are drawn again only for another width or another density of the screen', async () => {
		const page = paper(600, 800);
		show(page);
		await screen.findAllByRole('img');
		await move(1, true);
		await waitFor(() => expect(page.drawings).toHaveLength(1));
		page.drawings[0].done();
		await waitFor(() => expect(canvases()).toEqual([[800, 1066]]));
		await move(1, false);
		await move(1, true);
		await settled();
		expect(page.drawings).toHaveLength(1);

		vi.stubGlobal('devicePixelRatio', 2);
		await move(1, false);
		await move(1, true);
		await waitFor(() => expect(page.drawings).toHaveLength(2));
		expect(page.drawings[1].pixels).toEqual([1600, 2133]);
	});

	it('get at most sixteen million pixels, a longer one coarser in its own shape', async () => {
		// A receipt forty times as long as it is wide: 800 pixels across would be 25.6 million.
		const receipt = paper(100, 4000);
		show(receipt);
		await screen.findAllByRole('img');
		await move(1, true);
		await waitFor(() => expect(receipt.drawings).toHaveLength(1));
		const [across, down] = receipt.drawings[0].pixels;
		expect(across * down).toBeLessThanOrEqual(16_000_000);
		expect(across * down).toBeGreaterThan(15_900_000);
		expect(down / across).toBeCloseTo(40, 0);
	});

	it('give their pixels back once ten others were looked at, and are drawn anew on return', async () => {
		const pages = Array.from({ length: 11 }, () => paper(600, 800));
		show(...pages);
		await screen.findAllByRole('img');
		for (const [index, page] of pages.entries()) {
			await move(index + 1, true);
			await waitFor(() => expect(page.drawings).toHaveLength(1));
			page.drawings[0].done();
			await waitFor(() => expect(canvases()[index]).toEqual([800, 1066]));
			await move(index + 1, false);
		}
		expect(canvases()).toEqual([[0, 0], ...Array.from({ length: 10 }, () => [800, 1066])]);
		await move(1, true);
		await waitFor(() => expect(pages[0].drawings).toHaveLength(2));
	});

	it('wait with their drawing until the zoom rests', async () => {
		fakeTime();
		const second = paper(600, 800);
		show(paper(600, 800), second);
		await elapseUntil(() => expect(names()).toHaveLength(2));
		await move(1, true); // it watches from here on
		const zoomIn = () => fireEvent.keyDown(screen.getByRole('document'), { key: '+' });
		await zoomIn();
		await move(2, true);
		await elapse(100);
		await zoomIn();
		await elapse(100);
		expect(second.drawings).toEqual([]);
		await elapse(100);
		expect(second.drawings).toHaveLength(1);
	});

	it('all stay drawn where more than ten came near while the zoom moved', async () => {
		fakeTime();
		const pages = Array.from({ length: 12 }, () => paper(600, 800));
		show(...pages);
		await elapseUntil(() => expect(names()).toHaveLength(12));
		await move(1, true); // it watches from here on
		await fireEvent.keyDown(screen.getByRole('document'), { key: '-' });
		for (const index of pages.keys()) await move(index + 1, true);
		await elapse(200);
		for (const { drawings } of pages) {
			drawings.at(-1)!.done();
			await elapse(0);
		}
		expect(canvases()).toEqual(pages.map(() => [800, 1066]));
	});

	it('are drawn no further once the viewer closed', async () => {
		const page = paper(600, 800);
		const { unmount } = show(page);
		await screen.findAllByRole('img');
		await move(1, true);
		await waitFor(() => expect(page.drawings).toHaveLength(1));
		unmount();
		expect(page.drawings[0].cancel).toHaveBeenCalledOnce();
	});

	describe('beside another version of it', () => {
		const ORIGINAL = ['/api/v1/documents/d1/original'];
		const MARKS = marksAt([{ page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] }], {
			key: 'total',
			label: 'Total'
		});
		const marked = () => document.querySelectorAll('[data-mark]').length;
		const drawings = () =>
			[...document.querySelectorAll('canvas')].map((canvas) => canvas.width > 0);
		const images = () =>
			[...document.querySelectorAll('img')].map((image) => image.getAttribute('src'));

		/** Shows the original of two pages, the first of them drawn. */
		async function opened(props: Partial<ComponentProps<typeof PdfViewer>> = {}) {
			const [first, second] = [paper(600, 800), paper(600, 800)];
			const original = file(first, second);
			pdfjs.getDocument.mockReturnValueOnce(original);
			const viewer = render(PdfViewer, {
				sources: ORIGINAL,
				version: 'original',
				original: 'aa',
				note: 'Preview',
				label: 'PDF',
				...props
			});
			await screen.findAllByRole('img');
			await move(1, true);
			await waitFor(() => expect(first.drawings).toHaveLength(1));
			first.drawings[0].done();
			await waitFor(() => expect(drawings()[0]).toBe(true));
			return { ...viewer, original, first };
		}
		const archive = { sources: SOURCES, version: 'archive', note: null, marks: MARKS };

		it('stays until that is open, which takes its place page by page', async () => {
			const download = held();
			const api = serve(download.route, { 'GET /api/v1/documents/d1/original': bytes });
			const { rerender, original } = await opened();
			const [view, pages] = [screen.getByRole('document'), screen.getAllByRole('img')];
			await rerender(archive);
			await waitFor(() => expect(download.asked).toBe(1));
			// The marks belong to what is on its way.
			expect([names().length, marked()]).toEqual([2, 0]);
			expect(screen.getByText(/Preview/)).toBeTruthy();
			expect(screen.queryByText(m.loading())).toBeNull();

			const read = paper(600, 800);
			pdfjs.getDocument.mockReturnValueOnce(file(read, paper(600, 800)));
			download.answer(bytes());
			await waitFor(() => expect(marked()).toBe(1));
			expect(screen.queryByText(/Preview/)).toBeNull();
			expect([screen.getByRole('document'), ...screen.getAllByRole('img')]).toEqual([
				view,
				...pages
			]);
			expect(original.destroy).toHaveBeenCalledOnce();
			// The drawing of before stands until the new one is done.
			await waitFor(() => expect(read.drawings).toHaveLength(1));
			expect(drawings()[0]).toBe(true);
			// Read anew with every event, the document names the same file.
			await rerender({ ...archive, sources: [...SOURCES] });
			await settled();
			expect(calls(api).filter((call) => call.includes('/d1/'))).toEqual([
				'GET /api/v1/documents/d1/original',
				'GET /api/v1/documents/d1/archive'
			]);
		});

		it('leaves no drawing of before on a page that cannot be drawn', async () => {
			serve(bytes, { 'GET /api/v1/documents/d1/original': bytes });
			const { rerender } = await opened();
			const broken = paper(600, 800);
			pdfjs.getDocument.mockReturnValueOnce(file(broken, paper(600, 800)));
			await rerender(archive);
			await waitFor(() => expect(broken.drawings).toHaveLength(1));
			broken.drawings[0].fail(new Error('Unknown font.'));
			expect(await screen.findByText(missing('1', '2'))).toBeTruthy();
			expect(drawings()[0]).toBe(false);
		});

		it('stays where that does not come, which it says above the pages', async () => {
			serve(
				inTurn(() => problem(500, { detail: 'boom' }), bytes),
				{ 'GET /api/v1/documents/d1/original': bytes }
			);
			const { rerender } = await opened();
			await rerender({ ...archive, original: 'aa' });
			expect(await screen.findByText('boom')).toBeTruthy();
			expect([names().length, marked()]).toEqual([2, 0]);
			pdfjs.getDocument.mockReturnValueOnce(file(paper(600, 800)));
			await userEvent.click(screen.getByRole('button', { name: m.retry() }));
			await waitFor(() => expect(marked()).toBe(1));
			expect(screen.queryByText('boom')).toBeNull();
		});

		it('goes where another original does not come', async () => {
			serve(() => problem(500, { detail: 'boom' }), {
				'GET /api/v1/documents/d1/original': bytes
			});
			const { rerender, original } = await opened();
			await rerender({ ...archive, original: 'bb' });
			expect(await screen.findByText('boom')).toBeTruthy();
			expect(screen.queryAllByRole('img')).toEqual([]);
			expect(original.destroy).toHaveBeenCalledOnce();
		});

		it('stays while there is only page images of it', async () => {
			serve(bytes, { 'GET /api/v1/documents/d1/original': bytes });
			const { rerender } = await opened({ note: null });
			const later = { sources: null, version: 'images', images: ['/p/1', '/p/2'], note: 'Preview' };
			await rerender(later);
			expect(await screen.findByText(/Preview/)).toBeTruthy();
			expect([names().length, images()]).toEqual([2, []]);
			// Those of another original are not its own.
			await rerender({ ...later, version: 'other', original: 'bb' });
			await waitFor(() => expect(images()).toEqual(['/p/1', '/p/2']));
		});

		it('drops a file that comes after another one was asked for', async () => {
			const download = held();
			serve(download.route, { 'GET /api/v1/documents/d1/original': bytes });
			const { rerender } = await opened();
			await rerender(archive);
			await waitFor(() => expect(download.asked).toBe(1));
			await rerender({ sources: null, version: 'images' });
			download.answer(bytes());
			await settled();
			expect(pdfjs.getDocument).toHaveBeenCalledOnce();
			expect(marked()).toBe(0);
		});

		it('comes for the page images, each of which stays until its page is drawn', async () => {
			serve(bytes);
			const { rerender } = render(PdfViewer, {
				sources: null,
				version: 'images',
				images: ['/p/1', '/p/2', '/p/3'],
				note: 'Preview',
				label: 'PDF'
			});
			await waitFor(() => expect(images()).toEqual(['/p/1', '/p/2', '/p/3']));
			expect(screen.getByText(/Preview/)).toBeTruthy();
			const [one, two] = document.querySelectorAll('img');
			for (const image of [one, two]) {
				Object.defineProperty(image, 'naturalWidth', { value: 1000 });
				Object.defineProperty(image, 'naturalHeight', { value: 1500 });
				await fireEvent.load(image);
			}
			expect(sizes()[0]).not.toEqual(sizes()[2]);
			await move(1, true);
			const page = paper(600, 800);
			pdfjs.getDocument.mockReturnValueOnce(file(page, paper(600, 800), paper(600, 800)));
			await rerender(archive);
			// The third image was not there yet: nothing asks for it any more.
			await waitFor(() => expect(images()).toEqual(['/p/1', '/p/2']));
			expect(document.querySelector('img')).toBe(one);
			await waitFor(() => expect(page.drawings).toHaveLength(1));
			page.drawings[0].done();
			await waitFor(() => expect(images()).toEqual(['/p/2']));
		});
	});
});
