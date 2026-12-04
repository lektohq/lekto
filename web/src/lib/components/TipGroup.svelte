<script lang="ts" module>
	import { getContext } from 'svelte';

	const KEY = Symbol('tip-group');

	/** The group a `TipOption` names its option in. */
	export interface TipGroupContext {
		name: (text: string) => void;
	}

	export function tipGroup(): TipGroupContext {
		const group = getContext<TipGroupContext | undefined>(KEY);
		if (!group) throw new Error('TipOption stands outside a TipGroup');
		return group;
	}
</script>

<script lang="ts">
	import { setContext, type Snippet } from 'svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';

	// One app tooltip for the options of a picker (swatches, icons; web/DESIGN.md, "Help and
	// tooltips"): each `TipOption` in `children` is a trigger of it and names its option as the
	// pointer or Tab comes. One box for the grid, not one per option: an icon search shows
	// hundreds.
	let { children }: { children: Snippet } = $props();

	let text = $state('');
	setContext<TipGroupContext>(KEY, { name: (next) => (text = next) });
</script>

<Tooltip.Root>
	{@render children()}
	<Tooltip.Content>{text}</Tooltip.Content>
</Tooltip.Root>
