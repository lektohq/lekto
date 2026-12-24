<script lang="ts">
	import { STEP_TINT, TONE_EDGE, TONE_TEXT } from '#lib/tones.ts';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import type { Snippet } from 'svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// A group of a rule's dry run, the same for document and mail rules (web/DESIGN.md, "A
	// rule's dry run"): a card whose head says once what the rule does to all of its items
	// (`head`), how many they are, and folds the group; the items below as rows. A group the
	// rule cannot act on alone (`conflict`) has a yellow head with a warning sign in place of the
	// box that chooses it (`lead`).
	const id = $props.id();
	let {
		label,
		count,
		conflict = false,
		open,
		onfold,
		lead,
		head,
		children
	}: {
		/** Names the group; its count unless given. */
		label?: string;
		/** The count beside the head ("12 Dokumente"). */
		count: string;
		conflict?: boolean;
		open: boolean;
		onfold: () => void;
		lead?: Snippet;
		head: Snippet;
		children: Snippet;
	} = $props();

	const name = $derived(label ?? count);
</script>

<Card.Root
	as="section"
	size="flush"
	class={cn('overflow-hidden', conflict && TONE_EDGE.yellow)}
	aria-label={name}
>
	<div
		class={cn(
			'flex items-center gap-3 px-4 py-3',
			open && 'border-b',
			conflict ? STEP_TINT.yellow : 'bg-muted/50'
		)}
	>
		{#if conflict}
			<TriangleAlert class="size-4 shrink-0 {TONE_TEXT.yellow}" aria-hidden="true" />
		{:else if lead}
			{@render lead()}
		{/if}
		<div class="flex min-w-0 flex-1 flex-wrap items-center gap-x-5 gap-y-1.5">
			{@render head()}
		</div>
		<span class="shrink-0 text-sm text-muted-foreground">{count}</span>
		<IconButton
			size="sm"
			label={open ? m.rule_group_fold() : m.rule_group_unfold()}
			aria-expanded={open}
			aria-controls={open ? `${id}-items` : undefined}
			onclick={onfold}
		>
			<ChevronDown
				class={cn('motion-safe:transition-transform', open && 'rotate-180')}
				aria-hidden="true"
			/>
		</IconButton>
	</div>
	{#if open}
		<ul id="{id}-items" class="divide-y">{@render children()}</ul>
	{/if}
</Card.Root>
