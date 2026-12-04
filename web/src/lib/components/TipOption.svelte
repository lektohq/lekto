<script lang="ts">
	import { mergeProps } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { tipGroup } from '#lib/components/TipGroup.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';

	// An option of a picker in a `TipGroup`: the group's tooltip names it (`text`). Render the
	// option in `children` with the props it gets; set its own `tabindex` after them (a grid
	// keeps one tab stop).
	let {
		text,
		children
	}: {
		text: string;
		children: Snippet<[Record<string, unknown>]>;
	} = $props();

	const group = tipGroup();
	const name = () => group.name(text);
</script>

<Tooltip.Trigger>
	{#snippet child({ props })}{@render children(
			mergeProps({ onpointerenter: name, onpointermove: name, onfocus: name }, props)
		)}{/snippet}
</Tooltip.Trigger>
