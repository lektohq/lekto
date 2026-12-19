<script lang="ts">
	import Eye from '@lucide/svelte/icons/eye';
	import Pencil from '@lucide/svelte/icons/pencil';
	import IconButton from '#lib/components/IconButton.svelte';
	import { cn } from '#lib/utils.ts';

	// The pencil that opens an item's editor: last in its row, in a column of its own behind a
	// line, apart from the row's other buttons, chips and counts. Every list
	// whose items have an editor has it: master data, spaces, webhooks, rules, users. A link with
	// `href`, else a button. As a direct child of the row it is as high as the row's content. An
	// editor that opens only to be read (`viewing`: the person may not change the item) has an eye.
	let {
		label,
		href,
		onclick,
		viewing = false,
		class: className = ''
	}: {
		label: string;
		href?: string;
		onclick?: () => void;
		viewing?: boolean;
		class?: string;
	} = $props();
</script>

<div class={cn('flex shrink-0 items-center self-stretch border-l pl-2', className)}>
	<IconButton {label} {href} {onclick}>
		{#if viewing}<Eye aria-hidden="true" />{:else}<Pencil aria-hidden="true" />{/if}
	</IconButton>
</div>
