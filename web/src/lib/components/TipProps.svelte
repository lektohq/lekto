<script lang="ts">
	import { onDestroy } from 'svelte';

	// What the trigger of a `Tip`'s tooltip renders: no element, for the element stands already,
	// outside the tooltip that came later. It hands the trigger's props to `Tip`, which spreads
	// them on that element, and takes them back when the tooltip goes.
	let {
		props,
		to
	}: {
		props: Record<string, unknown>;
		to: (props: Record<string, unknown> | null) => void;
	} = $props();

	$effect.pre(() => to(props));
	onDestroy(() => to(null));
</script>
