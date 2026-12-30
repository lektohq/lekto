<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import { onDestroy, onMount, type Snippet } from 'svelte';
	import { apiFetch } from '#lib/api/fetch.ts';
	import { apiError, ApiError } from '#lib/api/problem.ts';
	import PageViewer from '#lib/components/PageViewer.svelte';
	import type { Mark, Place } from '#lib/document-view.ts';
	import { pdfReader, type OpenPdf } from '#lib/viewer/pdf.ts';
	import { PdfPages } from '#lib/viewer/pdf-pages.svelte.ts';
	import type { Layout } from '#lib/viewer/zoom.ts';
	import { describeError, PartGone } from '#lib/errors.ts';
	import { m } from '#lib/paraglide/messages.js';

	// Shows a PDF (PDF.js, `lib/viewer/pdf.ts`) in the page viewer: its pages side by side, zoomed
	// by gesture. The file comes through the API client's fetch. A page is drawn when it comes
	// near the view, and anew at its size once a zoom has come to rest; until then it is scaled.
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

	let viewer = $state<PageViewer | null>(null);
	let pdf = $state.raw<PdfPages | null>(null);
	let loading = $state(true);
	let problem = $state<string | null>(null);
	/** The file being read, until its pages stand. */
	let coming: OpenPdf | null = null;
	let destroyed = false;

	/** No source has the file. */
	class MissingFile extends Error {}

	async function open() {
		loading = true;
		problem = null;
		coming?.close();
		coming = null;
		// PDF.js loads while the file is on its way.
		const loaded = pdfReader();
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
			const read = await loaded;
			// The viewer may have closed while the file was on its way: then no document is opened.
			if (destroyed) return;
			coming = read(data);
			const pages = await PdfPages.of(coming);
			if (destroyed) return;
			coming = null;
			pdf = pages;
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

	/** Scroll so that the place stands in the upper third of the view. */
	export function reveal(place: Place) {
		viewer?.reveal(place);
	}

	onMount(() => {
		void open();
	});
	onDestroy(() => {
		destroyed = true;
		coming?.close();
		pdf?.close();
	});
</script>

<PageViewer
	bind:this={viewer}
	sizes={pdf?.sizes ?? []}
	missing={pdf?.missing}
	{label}
	{marks}
	{start}
	{loading}
	{problem}
	onretry={() => void open()}
	{end}
	{onpage}
	onshow={(number, node) => pdf?.show(number, node)}
	onhide={(number) => pdf?.hide(number)}
	onsettle={(pages) => {
		for (const { number, node } of pages) pdf?.show(number, node);
	}}
>
	{#snippet page()}
		<canvas class="size-full" aria-hidden="true"></canvas>
	{/snippet}
</PageViewer>
