// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.

import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist/legacy/build/pdf.mjs';
import { SvelteSet } from 'svelte/reactivity';
import { DrawnPages } from '#lib/drawn-pages.ts';
import type { OpenPdf } from '#lib/viewer/pdf.ts';
import type { PageSize } from '#lib/viewer/zoom.ts';

/** PDF points to CSS pixels: 100 % is a page's printed size. */
const POINT = 96 / 72;
/** The most pixels a page's canvas gets; beyond it a page is drawn coarser. */
const MOST_PIXELS = 16_000_000;

/** The pages of an open PDF: how large each is, and their drawing on the canvases of a page
 * viewer (`PdfViewer`). */
export class PdfPages {
	/** Each page's size at 100 %, in CSS pixels. */
	readonly sizes: readonly PageSize[];
	/** The pages that could not be read or drawn. */
	readonly missing: SvelteSet<number>;
	/** The pages that were drawn, those let go since among them. */
	readonly drawn = new SvelteSet<number>();

	readonly #file: OpenPdf;
	readonly #doc: PDFDocumentProxy;
	#closed = false;
	// Plain bookkeeping, nothing in the markup reads these.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	readonly #tasks = new Map<number, RenderTask>();
	/** The width in CSS pixels and the device pixel ratio each page was last drawn for. */
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	readonly #targets = new Map<number, string>();
	/** Which pages stay drawn: those near the view and the last few beside them
	 * (`lib/drawn-pages.ts`); the canvas of any other is emptied, and drawn again on its return. */
	readonly #kept = new DrawnPages<HTMLCanvasElement>();

	private constructor(
		file: OpenPdf,
		doc: PDFDocumentProxy,
		sizes: readonly PageSize[],
		missing: readonly number[]
	) {
		this.#file = file;
		this.#doc = doc;
		this.sizes = sizes;
		this.missing = new SvelteSet(missing);
	}

	/** Read `file` and the size of its every page. One that cannot be read is `missing` and as
	 * large as the page before it, or as the first that was read. */
	static async of(file: OpenPdf): Promise<PdfPages> {
		const doc = await file.document;
		// All at once.
		const pages = await Promise.allSettled(
			Array.from({ length: doc.numPages }, (_, index) => doc.getPage(index + 1))
		);
		const read = pages.map((page) => {
			if (page.status === 'rejected') return null;
			const viewport = page.value.getViewport({ scale: 1 });
			return { width: viewport.width * POINT, height: viewport.height * POINT };
		});
		const first = read.find((size) => size !== null);
		if (!first) throw new Error('None of the pages can be read.');
		const missing: number[] = [];
		let last = first;
		const sizes = read.map((size, index) => {
			if (size) last = size;
			else missing.push(index + 1);
			return last;
		});
		return new PdfPages(file, doc, sizes, missing);
	}

	/** A page near the view: drawn at the size it has now, and kept while it is there. */
	show(number: number, node: HTMLElement): void {
		this.#kept.show(number);
		void this.#draw(number, node);
	}

	/** The page left the view. */
	hide(number: number): void {
		this.#kept.hide(number);
	}

	/** Draw no further, and give the file back. What is drawn near the view stands until another
	 * file is drawn over it, or the viewer goes. */
	close(): void {
		this.#closed = true;
		for (const task of this.#tasks.values()) task.cancel();
		for (const [number, canvas] of this.#kept.away()) this.#release(number, canvas);
		this.#file.close();
	}

	/** Draw a page for the width it stands at now; aside, then copied over at once: a page
	 * never stands blank while it sharpens. One that stays blank is `missing`, until a later
	 * drawing succeeds. */
	async #draw(number: number, node: HTMLElement) {
		const canvas = node.querySelector('canvas');
		const width = Math.round(node.clientWidth);
		const ratio = window.devicePixelRatio || 1;
		// The same CSS width on a screen of another density (the window moved) is drawn anew.
		const target = `${width}@${ratio}`;
		if (this.#closed || !canvas || width === 0 || this.#targets.get(number) === target) return;
		this.#targets.set(number, target);
		this.#tasks.get(number)?.cancel();
		// No longer once the viewer is gone, the page let go, or a newer drawing of it has begun.
		const wanted = () => !this.#closed && this.#targets.get(number) === target;
		const sheet = window.document.createElement('canvas');
		try {
			const page = await this.#doc.getPage(number);
			if (!wanted()) return;
			const unscaled = page.getViewport({ scale: 1 });
			let scale = (width / unscaled.width) * ratio;
			const pixels = unscaled.width * unscaled.height * scale * scale;
			if (pixels > MOST_PIXELS) scale *= Math.sqrt(MOST_PIXELS / pixels);
			const viewport = page.getViewport({ scale });
			sheet.width = Math.floor(viewport.width);
			sheet.height = Math.floor(viewport.height);
			const task = page.render({ canvas: sheet, viewport });
			this.#tasks.set(number, task);
			await task.promise;
			this.#tasks.delete(number);
			this.missing.delete(number);
			this.drawn.add(number);
			canvas.width = sheet.width;
			canvas.height = sheet.height;
			canvas.getContext('2d')?.drawImage(sheet, 0, 0);
			for (const [other, held] of this.#kept.drew(number, canvas)) this.#release(other, held);
		} catch {
			if (!wanted()) return; // cancelled
			this.#tasks.delete(number);
			this.#targets.delete(number);
			// Drawn before at another size, it stays as it is; what another file drew there goes.
			if (this.#kept.has(number)) return;
			this.missing.add(number);
			canvas.width = 0;
		} finally {
			// The sheet it was drawn on aside is done with: its pixels go at once.
			sheet.width = 0;
		}
	}

	/** Let go of a page far from the view: its pixels, and a drawing of it still on its way. */
	#release(number: number, canvas: HTMLCanvasElement) {
		this.#tasks.get(number)?.cancel();
		this.#tasks.delete(number);
		this.#targets.delete(number);
		canvas.width = 0;
		canvas.height = 0;
	}
}
