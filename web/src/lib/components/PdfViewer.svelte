<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import { onDestroy, untrack, type Snippet } from 'svelte';
	import { apiFetch } from '#lib/api/fetch.ts';
	import { apiError, ApiError } from '#lib/api/problem.ts';
	import PageViewer from '#lib/components/PageViewer.svelte';
	import PageImage from '#lib/components/pages/PageImage.svelte';
	import type { Mark, Place } from '#lib/document-view.ts';
	import { ImagePages } from '#lib/viewer/image-pages.svelte.ts';
	import { pdfReader, type OpenPdf } from '#lib/viewer/pdf.ts';
	import { PdfPages } from '#lib/viewer/pdf-pages.svelte.ts';
	import type { Layout } from '#lib/viewer/zoom.ts';
	import { describeError, PartGone } from '#lib/errors.ts';
	import { m } from '#lib/paraglide/messages.js';

	// Shows a PDF (PDF.js, `lib/viewer/pdf.ts`) in the page viewer: its pages side by side, zoomed
	// by gesture. The file comes through the API client's fetch. A page is drawn when it comes
	// near the view, and anew at its size once a zoom has come to rest; until then it is scaled.
	// Another file (`version`) is read while the pages before it stand, and takes their place where
	// the reader is. While there is none yet (`sources` null), the one open stays, and where none
	// is, `images` of the pages stand in.
	let {
		sources,
		version = '',
		original = '',
		images = [],
		label,
		marks = [],
		note = null,
		start = null,
		end,
		onsource,
		onpage
	}: {
		sources: readonly string[] | null;
		/** Another one is another file, also at the same address. */
		version?: string;
		/** What the pages belong to: those of another one never stay for good. */
		original?: string;
		/** The addresses of the page images. */
		images?: readonly string[];
		label: string;
		/** On the pages of this version only. */
		marks?: readonly Mark[];
		/** Said beside the page count of what stands for this version. */
		note?: string | null;
		/** How the viewer starts (`PageViewer`). */
		start?: Layout | null;
		/** At the end of the toolbar (the switch of a pane). */
		end?: Snippet;
		onsource?: (source: string) => void;
		/** The page in the upper third of the view, and how many there are. */
		onpage?: (current: number, total: number) => void;
	} = $props();

	let viewer = $state<PageViewer | null>(null);
	/** What the pages in view are of; null while there are none. */
	let standing = $state.raw<{ version: string; original: string; note: string | null } | null>(
		null
	);
	/** The PDF they come from; null for page images. */
	let pdf = $state.raw<PdfPages | null>(null);
	/** The page images that stand in, and, below a PDF that took their place, stay until its own
	 * pages are drawn. */
	let standIn = $state.raw<ImagePages | null>(null);
	let loading = $state(true);
	let problem = $state<string | null>(null);
	/** The file being read, until its pages stand. */
	let coming: OpenPdf | null = null;
	// Counts what is asked for: an answer to anything but the last is dropped.
	let turns = 0;

	/** No source has the file. */
	class MissingFile extends Error {}

	/** Turn to the version asked for. */
	async function turn() {
		const mine = (turns += 1);
		drop();
		if (!sources) {
			if (pdf && standing?.original === original) {
				standing = { ...standing, note };
				settled();
			} else {
				const shown = images.map((src) => ({ src }));
				await put(null, new ImagePages(() => shown));
			}
			return;
		}
		loading = true;
		try {
			const pages = await read(sources, mine);
			if (pages) await put(pages, pdf ? null : standIn);
		} catch (error) {
			if (mine !== turns) return;
			drop();
			const trouble = said(error);
			if (standing && standing.original !== original) await put(null, null, trouble);
			else settled(trouble);
		}
	}

	/** Give back the file being read. */
	function drop() {
		coming?.close();
		coming = null;
	}

	/** The pages of the first source that exists; null once something else is asked for. */
	async function read(from: readonly string[], mine: number): Promise<PdfPages | null> {
		// PDF.js loads while the file is on its way.
		const loaded = pdfReader();
		// Reported where it is awaited; when the file fails first, it is no unhandled rejection.
		loaded.catch(() => {});
		let response: Response | null = null;
		for (const src of from) {
			const answer = await apiFetch(new Request(new URL(src, location.origin)));
			if (answer.ok) {
				response = answer;
				if (mine === turns) onsource?.(src);
				break;
			}
			if (answer.status !== 404) throw await apiError(answer);
		}
		if (!response) throw new MissingFile();
		const data = new Uint8Array(await response.arrayBuffer());
		const open = await loaded;
		// Closed, or another file asked for, while this one was on its way: it is not opened.
		if (mine !== turns) return null;
		coming = open(data);
		const pages = await PdfPages.of(coming);
		if (mine !== turns) return null;
		coming = null;
		return pages;
	}

	/** Why the file cannot be shown: in the reader's language, never the words of pdf.js or of the
	 * browser. What the API or the network said as everywhere, anything else as a file that cannot
	 * be shown. */
	function said(error: unknown): string {
		if (error instanceof MissingFile) return m.pdf_missing();
		if (error instanceof ApiError || error instanceof PartGone || error instanceof TypeError)
			return describeError(error);
		return m.pdf_unreadable();
	}

	/** Put these pages in place of those that stand, where the reader is. */
	async function put(
		pages: PdfPages | null,
		pictures: ImagePages | null,
		trouble: string | null = null
	) {
		await viewer?.exchange(() => {
			pdf?.close();
			pdf = pages;
			standIn = pictures;
			standing = pages || pictures ? { version, original, note } : null;
			settled(trouble);
		});
	}

	/** What was asked for stands, or `trouble` says why it does not. */
	function settled(trouble: string | null = null) {
		loading = false;
		problem = trouble;
	}

	/** The image of a page: while no PDF is open, and below its page until that is drawn. */
	function imageOf(number: number): string | undefined {
		if (!pdf) return standIn?.page(number)?.src;
		if (pdf.drawn.has(number) || pdf.missing.has(number)) return undefined;
		return standIn?.loaded(number)?.src;
	}

	/** Scroll so that the place stands in the upper third of the view. */
	export function reveal(place: Place) {
		viewer?.reveal(place);
	}

	// By its value: the document is read anew with every event, its file is the same.
	const asked = $derived(version);
	$effect(() => {
		void asked;
		untrack(() => void turn());
	});
	onDestroy(() => {
		turns += 1;
		drop();
		pdf?.close();
	});
</script>

<PageViewer
	bind:this={viewer}
	sizes={pdf?.sizes ?? standIn?.sizes ?? []}
	missing={pdf?.missing}
	{label}
	marks={standing?.version === version ? marks : []}
	note={standing?.note}
	{start}
	loading={loading && !standing}
	{problem}
	onretry={() => void turn()}
	{end}
	{onpage}
	onshow={(number, node) => pdf?.show(number, node)}
	onhide={(number) => pdf?.hide(number)}
	onsettle={(pages) => {
		for (const { number, node } of pages) pdf?.show(number, node);
	}}
>
	{#snippet page(number: number)}
		{const image = $derived(imageOf(number))}
		{#if image}
			<PageImage
				src={image}
				class="absolute inset-0 size-full object-contain"
				onsize={(width, height) => standIn?.measured(number, width, height)}
			/>
		{/if}
		{#if pdf}<canvas class="absolute inset-0 size-full" aria-hidden="true"></canvas>{/if}
	{/snippet}
</PageViewer>
