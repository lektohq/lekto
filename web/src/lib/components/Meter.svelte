<script lang="ts">
	import { formatPercent } from '#lib/i18n.ts';
	import { cn } from '#lib/utils.ts';

	// A share as a bar: how much of the whole there is or how often something was right. Not how
	// far a task is (that is `ui/progress`). Without a `label` its number stands in words beside
	// it, and the bar is left to the eye.
	let {
		value,
		label,
		size = 'md',
		class: className = ''
	}: {
		/** From 0 to 1. */
		value: number;
		label?: string;
		size?: 'sm' | 'md' | 'lg';
		class?: string;
	} = $props();

	const HEIGHTS = { sm: 'h-1.5', md: 'h-2.5', lg: 'h-3' };
	const role = $derived(
		label === undefined
			? { 'aria-hidden': true as const }
			: {
					role: 'meter',
					'aria-label': label,
					'aria-valuemin': 0,
					'aria-valuemax': 100,
					'aria-valuenow': Math.round(value * 100),
					'aria-valuetext': formatPercent(value)
				}
	);
</script>

<div {...role} class={cn('overflow-hidden rounded-full bg-muted', HEIGHTS[size], className)}>
	<div class="h-full rounded-full bg-primary" style:width="{value * 100}%"></div>
</div>
