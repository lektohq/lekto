<script lang="ts">
	import type { Snippet } from 'svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';

	// An option of a picker in a `TipGroup`: the group's tooltip names it (`text`) while it
	// stands at it. Render the option in `children` with the props it gets; set its own
	// `tabindex` after them (a grid keeps one tab stop).
	let {
		text,
		children
	}: {
		text: string;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();
</script>

<Tooltip.Trigger payload={text}>
	{#snippet child({ props })}{@render children(props)}{/snippet}
</Tooltip.Trigger>
