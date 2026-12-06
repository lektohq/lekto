<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import type { ComponentProps } from 'svelte';
	import type PageEditorPart from './PageEditor.svelte';

	// The page editor, loaded when it first opens (WP-K04). It stays once loaded, also while it
	// closes.
	let { open = $bindable(false), ...rest }: ComponentProps<typeof PageEditorPart> = $props();

	let wanted = $state(false);
	$effect(() => {
		if (open) wanted = true;
	});
</script>

{#if wanted}
	{#await import('./PageEditor.svelte') then { default: PageEditor }}
		<PageEditor bind:open {...rest} />
	{/await}
{/if}
