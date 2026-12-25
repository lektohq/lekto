<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import type {
		PDFDocumentLoadingTask,
		PDFDocumentProxy,
		RenderTask
	} from 'pdfjs-dist/legacy/build/pdf.mjs';
	import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
	import { onDestroy, onMount, type Snippet } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { apiFetch } from '#lib/api/fetch.ts';
	import { apiError, ApiError } from '#lib/api/problem.ts';
	import { loadPart } from '#lib/app-part.ts';
	import { BASE } from '#lib/base.ts';
	import PageViewer from '#lib/components/PageViewer.svelte';
	import type { Mark, Place } from '#lib/document-view.ts';
	import type { Layout } from '#lib/viewer/zoom.ts';
	import { DrawnPages } from '#lib/drawn-pages.ts';
	import { describeError, PartGone } from '#lib/errors.ts';
	import { m } from '#lib/paraglide/messages.js';

	// Shows a PDF (PDF.js, worker and data files from this site) in the page viewer: its pages
	// side by side, zoomed by gesture. The file comes through the API client's fetch. A page is
	// drawn when it comes near the view, and anew at its size once a zoom has come to rest;
	// until then it is scaled.
	let {
		sources,
		label,
		marks = [],
		start = null,
		end,
		onsource,
		onpage
	}: {
		sources: readonly string[];
		label: string;
		marks?: readonly Mark[];
		/** How the viewer starts (`PageViewer`). */
		start?: Layout | null;
		/** At the end of the toolbar (the switch of a pane). */
		end?: Snippet;
		onsource?: (source: string) => void;
		/** The page in the upper third of the view, and how many there are. */
		onpage?: (current: number, total: number) => void;
	} = $props();

	/** PDF.js on demand (about half a megabyte), and its worker with it: PDF.js itself asks for
	 * the worker once, and never again after it did not arrive. */
	async function library() {
		const [pdfjs] = await loadPart(() =>
			Promise.all([import('pdfjs-dist/legacy/build/pdf.mjs'), worker()])
		);
		pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
		return pdfjs;
	}

	/** The worker's file, for the browser's cache. */
	async function worker() {
		const answer = await fetch(new Request(new URL(workerUrl, location.origin)));
		if (!answer.ok) throw new TypeError(`Failed to fetch the worker (${answer.status})`);
		await answer.arrayBuffer();
	}

	/** PDF points to CSS pixels: 100 % is a page's printed size. */
	const POINT = 96 / 72;
	/** The most pixels a page's canvas gets; beyond it a page is drawn coarser. */
	const MOST_PIXELS = 16_000_000;

	let viewer = $state<PageViewer | null>(null);
	let sizes = $state<{ width: number; height: number }[]>([]);
	/** The pages that could not be read or drawn. */
	const missing = new SvelteSet<number>();
	let loading = $state(true);
	let problem = $state<string | null>(null);
	let doc: PDFDocumentProxy | null = null;
	let loadingTask: PDFDocumentLoadingTask | null = null;
	let destroyed = false;
	// Plain bookkeeping, nothing in the markup reads these.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const tasks = new Map<number, RenderTask>();
	// The width in CSS pixels and the device pixel ratio each page was last drawn for.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity
	const drawn = new Map<number, string>();
	// Which pages stay drawn: those near the view and the last few beside them
	// (`lib/drawn-pages.ts`); the canvas of any other is emptied, and drawn again on its return.
	const kept = new DrawnPages<HTMLCanvasElement>();

	/** No source has the file. */
	class MissingFile extends Error {}

	async function open() {
		loading = true;
		problem = null;
		missing.clear();
		// PDF.js loads while the file is on its way.
		const loaded = library();
		// Reported where it is awaited; when the file fails first, it is no unhandled rejection.
		loaded.catch(() => {});
		try {
			// The first source that exists: the archive PDF, else the original.
			let response: Response | null = null;
			for (const src of sources) {
				const answer = await apiFetch(new Request(new URL(src, location.origin)));
				if (answer.ok) {
					response = answer;
					onsource?.(src);
					break;
				}
				if (answer.status !== 404) throw await apiError(answer);
			}
			if (!response) throw new MissingFile();
			const data = new Uint8Array(await response.arrayBuffer());
			const pdfjs = await loaded;
			// The viewer may have closed while the file was on its way: then no document is opened,
			// and one that finished opening meanwhile is dropped.
			if (destroyed) return;
			loadingTask = pdfjs.getDocument({
				data,
				wasmUrl: `${BASE}/pdfjs/wasm/`,
				standardFontDataUrl: `${BASE}/pdfjs/standard_fonts/`,
				cMapUrl: `${BASE}/pdfjs/cmaps/`,
				cMapPacked: true,
				iccUrl: `${BASE}/pdfjs/iccs/`
			});
			doc = await loadingTask.promise;
			if (destroyed) {
				void loadingTask.destroy();
				return;
			}
			await measure();
		} catch (error) {
			// In the reader's language, never the words of pdf.js or of the browser: what the API or
			// the network said as everywhere, anything else as a file that cannot be shown.
			problem =
				error instanceof MissingFile
					? m.pdf_missing()
					: error instanceof ApiError || error instanceof PartGone || error instanceof TypeError
						? describeError(error)
						: m.pdf_unreadable();
		} finally {
			loading = false;
		}
	}

	/** The size of every page at 100 %. One that cannot be read is `missing` and as large as the
	 * page before it, or as the first that was read. */
	async function measure() {
		if (!doc) return;
		const pdf = doc;
		// All at once.
		const pages = await Promise.allSettled(
			Array.from({ length: pdf.numPages }, (_, index) => pdf.getPage(index + 1))
		);
		if (destroyed) return;
		const read = pages.map((page) => {
			if (page.status === 'rejected') return null;
			const viewport = page.value.getViewport({ scale: 1 });
			return { width: viewport.width * POINT, height: viewport.height * POINT };
		});
		const first = read.find((size) => size !== null);
		if (!first) throw new Error('None of the pages can be read.');
		let last = first;
		sizes = read.map((size, index) => {
			if (size) last = size;
			else missing.add(index + 1);
			return last;
		});
	}

	/** Draw a page for the width it stands at now; aside, then copied over at once: a page
	 * never stands blank while it sharpens. One that stays blank is `missing`, until a later
	 * drawing succeeds. */
	async function draw(number: number, node: HTMLElement) {
		const canvas = node.querySelector('canvas');
		const width = Math.round(node.clientWidth);
		const ratio = window.devicePixelRatio || 1;
		// The same CSS width on a screen of another density (the window moved) is drawn anew.
		const target = `${width}@${ratio}`;
		if (!doc || destroyed || !canvas || width === 0 || drawn.get(number) === target) return;
		drawn.set(number, target);
		tasks.get(number)?.cancel();
		// No longer once the viewer is gone, the page let go, or a newer drawing of it has begun.
		const wanted = () => !destroyed && drawn.get(number) === target;
		const sheet = window.document.createElement('canvas');
		try {
			const page = await doc.getPage(number);
			if (!wanted()) return;
			const unscaled = page.getViewport({ scale: 1 });
			let scale = (width / unscaled.width) * ratio;
			const pixels = unscaled.width * unscaled.height * scale * scale;
			if (pixels > MOST_PIXELS) scale *= Math.sqrt(MOST_PIXELS / pixels);
			const viewport = page.getViewport({ scale });
			sheet.width = Math.floor(viewport.width);
			sheet.height = Math.floor(viewport.height);
			const task = page.render({ canvas: sheet, viewport });
			tasks.set(number, task);
			await task.promise;
			tasks.delete(number);
			missing.delete(number);
			canvas.width = sheet.width;
			canvas.height = sheet.height;
			canvas.getContext('2d')?.drawImage(sheet, 0, 0);
			for (const [other, held] of kept.drew(number, canvas)) release(other, held);
		} catch {
			if (!wanted()) return; // cancelled
			tasks.delete(number);
			drawn.delete(number);
			// Drawn before at another size, it stays as it is.
			if (!kept.has(number)) missing.add(number);
		} finally {
			// The sheet it was drawn on aside is done with: its pixels go at once.
			sheet.width = 0;
		}
	}

	/** Let go of a page far from the view: its pixels, and a drawing of it still on its way. */
	function release(number: number, canvas: HTMLCanvasElement) {
		tasks.get(number)?.cancel();
		tasks.delete(number);
		drawn.delete(number);
		canvas.width = 0;
		canvas.height = 0;
	}

	/** Scroll so that the place stands in the upper third of the view. */
	export function reveal(place: Place) {
		viewer?.reveal(place);
	}

	onMount(() => {
		void open();
	});
	onDestroy(() => {
		destroyed = true;
		for (const task of tasks.values()) task.cancel();
		void loadingTask?.destroy();
	});
</script>

<PageViewer
	bind:this={viewer}
	{sizes}
	{missing}
	{label}
	{marks}
	{start}
	{loading}
	{problem}
	onretry={() => void open()}
	{end}
	{onpage}
	onshow={(number, node) => {
		kept.show(number);
		void draw(number, node);
	}}
	onhide={(number) => kept.hide(number)}
	onsettle={(pages) => {
		for (const { number, node } of pages) void draw(number, node);
	}}
>
	{#snippet page()}
		<canvas class="size-full" aria-hidden="true"></canvas>
	{/snippet}
</PageViewer>
