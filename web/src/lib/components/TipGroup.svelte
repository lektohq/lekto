<script lang="ts">
	// Why it is built so: `.knowledge/decisions/2026-12-04-no-browser-tooltips.md`.
	import type { Snippet } from 'svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';

	// One app tooltip for the options of a picker (swatches, icons; web/DESIGN.md, "Help and
	// tooltips"): each `TipOption` in `options` is a trigger of it and brings its name along.
	// The box says the name of the option it stands at (the trigger's `payload`, which bits-ui
	// hands over with the trigger it shows for), never the one the pointer last moved over.
	// One box for the grid, not one per option.
	let { children: options }: { children: Snippet } = $props();
</script>

<Tooltip.Root>
	{#snippet children({ payload })}
		{@render options()}
		<Tooltip.Content>{payload}</Tooltip.Content>
	{/snippet}
</Tooltip.Root>
