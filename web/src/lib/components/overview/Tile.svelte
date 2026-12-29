<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { Component, Snippet } from 'svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';

	// A tile of the overview: what a place holds that waits for someone, under
	// its name and icon, and the way there at the foot. On a phone, two to a row, the whole tile
	// is the way there with a chevron in its head: the link takes the tile, its
	// words for screen readers only; a control inside stands above it (`relative z-10`), as the
	// button of the `problem` of its load does, above what was read before. While `loading`,
	// nothing read yet, it shows a skeleton of its figure.
	let {
		title,
		icon: Icon,
		href,
		go,
		problem = null,
		loading = false,
		onretry,
		children
	}: {
		title: string;
		icon: Component;
		href: string;
		/** The way there, a verb phrase ("Zum Posteingang"). */
		go: string;
		problem?: string | null;
		loading?: boolean;
		onretry?: () => void;
		children: Snippet;
	} = $props();
</script>

<Card.Root
	as="section"
	class="relative flex flex-col gap-3 max-sm:gap-2 max-sm:p-4"
	aria-label={title}
>
	<!-- On a narrow phone the title has a line of its own, under icon and chevron. One still too
	     long for its tile breaks with a hyphen, never off mid-word (web/DESIGN.md, "Typography");
	     icon and chevron stay on its first line. -->
	<div class="flex items-start gap-2 text-muted-foreground max-[390px]:flex-wrap">
		<Icon class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
		<Card.Title
			class="min-w-0 hyphens-auto text-foreground max-[390px]:order-last max-[390px]:basis-full"
		>
			{title}
		</Card.Title>
		<ChevronRight class="ms-auto mt-0.5 size-4 shrink-0 sm:hidden" aria-hidden="true" />
	</div>
	{#if problem}
		<div class="relative z-10"><LoadProblem {problem} {onretry} /></div>
	{/if}
	{#if !loading}
		{@render children()}
	{:else if !problem}
		<Skeleton class="h-9 w-24" />
	{/if}
	<a
		{href}
		class="mt-auto inline-flex min-h-8 items-center gap-1.5 self-start font-medium text-brand hover:underline max-sm:absolute max-sm:inset-0 max-sm:mt-0 max-sm:self-stretch max-sm:rounded-2xl"
	>
		<span class="max-sm:sr-only">{go}</span>
		<ArrowRight class="size-4 max-sm:hidden" aria-hidden="true" />
	</a>
</Card.Root>
