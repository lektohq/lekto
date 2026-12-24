<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import Send from '@lucide/svelte/icons/send';
	import { cn } from '#lib/utils.ts';

	// The icon of what a picker's search offers for a name it does not find: to make it, or, for
	// who may not, to propose it.
	let { proposes = false, class: className }: { proposes?: boolean; class?: string } = $props();

	const Icon = $derived(proposes ? Send : Plus);
</script>

<Icon class={cn('size-4 shrink-0', className)} aria-hidden="true" />
