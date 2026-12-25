<script lang="ts">
	import type { Snippet } from 'svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { cn } from '#lib/utils.ts';

	// The row of an item in a column of cards (web/DESIGN.md, "Lists"): what leads it, its name
	// with badges beside it, its lines, and its controls. The name leads to the item's page
	// (`href`) or opens its editor (`onclick`) and takes the whole row; the controls stand above
	// it. With neither, the row is only read.
	let {
		name,
		href,
		onclick,
		label,
		opener = $bindable(),
		lead,
		badges,
		lines,
		controls,
		class: className = ''
	}: {
		name: string;
		href?: string;
		onclick?: () => void;
		/** What a screen reader hears instead of the name. */
		label?: string;
		/** The button of the name, for the focus after a dialog. */
		opener?: HTMLElement | null;
		lead?: Snippet;
		badges?: Snippet;
		lines?: Snippet;
		controls?: Snippet;
		class?: string;
	} = $props();
</script>

<Card.Root as="li" size="row" class={cn('relative flex flex-wrap items-center gap-3', className)}>
	{@render lead?.()}
	<div class="flex min-w-0 flex-1 flex-col gap-1 break-words">
		<span class="flex flex-wrap items-center gap-2">
			{#if href !== undefined}
				<a
					{href}
					class="truncate font-medium after:absolute after:inset-0 hover:underline"
					aria-label={label}
				>
					{name}
				</a>
			{:else if onclick}
				<button
					bind:this={opener}
					type="button"
					class="truncate text-left font-medium after:absolute after:inset-0 hover:underline"
					aria-label={label}
					{onclick}
				>
					{name}
				</button>
			{:else}
				<span class="truncate font-medium">{name}</span>
			{/if}
			{@render badges?.()}
		</span>
		{@render lines?.()}
	</div>
	{#if controls}
		<div class="contents [&_:is(a,button)]:relative [&_:is(a,button)]:z-10">
			{@render controls()}
		</div>
	{/if}
</Card.Root>
