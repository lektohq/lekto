<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { components } from '#lib/api/schema.ts';
	import PdfViewer from '#lib/components/PdfViewer.svelte';
	import {
		hasArchive,
		pageImageHref,
		viewerFile,
		type Mark,
		type Place
	} from '#lib/document-view.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { Layout } from '#lib/viewer/zoom.ts';

	// A document's pages, the one way the document view and the Beam show them: the archive PDF
	// once it exists; until then the original PDF, or, where none is open when the page images
	// come (early, while the text is still being recognised), those. One takes the place of the
	// other where the reader stands. `marks` belong to the archive, so they stand on it only.
	let {
		document,
		label,
		marks = [],
		start = null,
		end,
		onpage
	}: {
		document: Pick<
			components['schemas']['DocumentDetails'],
			'id' | 'media_type' | 'page_count' | 'processing' | 'sha256'
		>;
		label: string;
		marks?: readonly Mark[];
		/** How the viewer starts (`PageViewer`). */
		start?: Layout | null;
		/** At the end of the toolbar (the switch of a pane). */
		end?: Snippet;
		/** The page in the upper third of the view, and how many there are. */
		onpage?: (current: number, total: number) => void;
	} = $props();

	const archive = $derived(hasArchive(document));
	const file = $derived(viewerFile(document));
	let pdf = $state<PdfViewer | null>(null);

	/** Scroll so that `place` (on the archive) stands in the upper third of the view. */
	export function reveal(place: Place) {
		pdf?.reveal(place);
	}
</script>

{#key document.id}
	<PdfViewer
		bind:this={pdf}
		sources={file.sources}
		version={file.version}
		original={document.sha256}
		images={Array.from({ length: document.page_count ?? 0 }, (_, index) =>
			pageImageHref(document.id, index + 1)
		)}
		{label}
		marks={archive ? marks : []}
		note={archive ? null : m.pages_preview()}
		{start}
		{end}
		{onpage}
	/>
{/key}
