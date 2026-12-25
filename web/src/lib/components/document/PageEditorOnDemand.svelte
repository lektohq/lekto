<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import type { ComponentProps } from 'svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import type PageEditorPart from './PageEditor.svelte';

	// The page editor, loaded when it first opens. It stays once loaded, also while it
	// closes.
	let { open = $bindable(false), ...rest }: ComponentProps<typeof PageEditorPart> = $props();
</script>

<OnDemand
	load={() => import('./PageEditor.svelte')}
	wanted={open}
	ahead={false}
	onfail={() => (open = false)}
>
	{#snippet children(PageEditor)}
		<PageEditor bind:open {...rest} />
	{/snippet}
</OnDemand>
