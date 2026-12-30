<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.
	import PageViewer from '#lib/components/PageViewer.svelte';
	import PageImage from '#lib/components/pages/PageImage.svelte';
	import type { Place, ShownPage } from '#lib/document-view.ts';
	import { TURNED, sideways } from '#lib/page-edit.ts';
	import { ImagePages } from '#lib/viewer/image-pages.svelte.ts';
	import type { Layout } from '#lib/viewer/zoom.ts';

	// The pages of an edit before they are stored (the Beam, `showPages`), as images in the viewer
	// of the PDF's: side by side, zoomed by gesture, each turned as it is to be.
	let {
		pages,
		label,
		start = null
	}: {
		pages: readonly ShownPage[];
		label: string;
		/** How the viewer starts (`PageViewer`). */
		start?: Layout | null;
	} = $props();

	const images = new ImagePages(() => pages);

	let viewer = $state<PageViewer | null>(null);

	/** Scroll so that `place` stands in the upper third of the view. */
	export function reveal(place: Place) {
		viewer?.reveal(place);
	}
</script>

<PageViewer bind:this={viewer} sizes={images.sizes} {label} {start}>
	{#snippet page(number: number)}
		{const shown = $derived(images.page(number))}
		{const aspect = $derived(images.aspect(number))}
		<!-- Turned sideways, the image is as wide as the box is high, and the other way round. -->
		<!-- The viewer names the page ("Seite 1 von 3"); the image inside says nothing more. -->
		<span class="relative block size-full overflow-hidden">
			<span
				class={[
					'absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2',
					TURNED[shown?.turn ?? 0]
				]}
				style:width={sideways(shown?.turn) ? `${100 / aspect}%` : '100%'}
				style:height={sideways(shown?.turn) ? `${100 * aspect}%` : '100%'}
			>
				{#if shown}
					<PageImage
						src={shown.src}
						class="size-full object-contain"
						onsize={(width, height) => images.measured(number, width, height)}
					/>
				{/if}
			</span>
		</span>
	{/snippet}
</PageViewer>
