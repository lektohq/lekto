<script lang="ts">
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import IconButton from '#lib/components/IconButton.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// "Auswählen" beside a list: turns its selection mode on and off (web/DESIGN.md, "Choosing
	// many"). With its word, or only its icon (`icon`) in a row of tools.
	let {
		on,
		onchange,
		icon = false,
		class: className = ''
	}: { on: boolean; onchange: (on: boolean) => void; icon?: boolean; class?: string } = $props();

	const look = $derived(cn(on && 'border-primary bg-panel text-primary', className));
	const toggle = () => onchange(!on);
</script>

{#if icon}
	<IconButton
		variant="outline"
		class={look}
		label={m.bulk_mode()}
		aria-pressed={on}
		onclick={toggle}
	>
		<ListChecks aria-hidden="true" />
	</IconButton>
{:else}
	<Button variant="outline" class={look} aria-pressed={on} onclick={toggle}>
		<ListChecks aria-hidden="true" />
		{m.bulk_mode()}
	</Button>
{/if}
