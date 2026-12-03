<script lang="ts">
	import Segmented from '#lib/components/Segmented.svelte';
	import { DECIDED_VIA, type DecidedVia } from '#lib/decided-via.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// The choice "Entschieden" of the page "System" (web/DESIGN.md, "System page"): which
	// decisions the numbers beside it count (`#lib/decided-via.ts`), its label before it.
	let {
		value = $bindable('all'),
		class: className = ''
	}: {
		value?: DecidedVia;
		class?: string;
	} = $props();

	const id = $props.id();
</script>

<div class={cn('flex items-center gap-2', className)}>
	<span {id} class="text-meta text-muted-foreground">{m.decided_by()}</span>
	<Segmented
		size="sm"
		labelledby={id}
		bind:value={() => value, (next) => (value = next as DecidedVia)}
		options={DECIDED_VIA.map((item) => ({ value: item.value, label: item.label() }))}
	/>
</div>
