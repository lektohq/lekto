<script lang="ts">
	import type { Snippet } from 'svelte';
	import { LANE_ICONS } from '#lib/components/LaneBadge.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import { Separator } from '#lib/components/ui/separator/index.ts';

	// The title of a group of the documents list: a month, a contact, how soon a deadline is,
	// with how many it holds and what they add up to (a lens);
	// and of the inbox: what is to be done (web/DESIGN.md, "Sticky heads", "Inbox"). It sticks
	// below the header where the page says (`--group-top`) until the next group's title pushes
	// it away; on a desktop the tools stand over the end of its line there. As high as a
	// button, it takes no more room in the list than a title of its size (`-my-2`). A group of
	// the inbox starts with the mark of its tone: its lane's icon as in `LaneBadge`, the dot
	// for new.
	let {
		count = null,
		sum = null,
		tone = null,
		children
	}: {
		/** How many documents the group holds, where the page names it (a lens, the inbox). */
		count?: string | null;
		/** What its documents add up to, in a lens that sums (`lib/sums.ts`). */
		sum?: string | null;
		/** A deadline passed (`overdue`) or near (`soon`); the inbox's red (`intervene`), yellow
		 * (`review`), new (`new`) or plain (`processing`) groups, each with its mark. */
		tone?: 'overdue' | 'soon' | 'intervene' | 'review' | 'new' | 'processing' | null;
		children: Snippet;
	} = $props();

	/** The lane whose icon marks a group of the inbox. */
	const LANES = { intervene: 'red', review: 'yellow', processing: 'running' } as const;
</script>

<SectionTitle
	size="card"
	class={[
		'sticky top-(--group-top) z-20 -my-2 flex h-10 items-center gap-3 bg-background',
		(tone === 'overdue' || tone === 'intervene') && 'text-lane-red-foreground',
		(tone === 'soon' || tone === 'review') && 'text-lane-yellow-foreground',
		tone === 'new' && 'text-brand'
	]}
>
	{#if tone === 'new'}
		<span class="-mr-1 flex shrink-0 items-center">
			<span class="size-2 rounded-full bg-primary" aria-hidden="true"></span>
		</span>
	{:else if tone === 'intervene' || tone === 'review' || tone === 'processing'}
		{@const Mark = LANE_ICONS[LANES[tone]]}
		<span class="-mr-1 flex shrink-0 items-center">
			{#if tone === 'processing'}
				<Mark class="size-4.5 text-muted-foreground" aria-hidden="true" />
			{:else}
				<Mark class="size-4.5" aria-hidden="true" strokeWidth={2.2} />
			{/if}
		</span>
	{/if}
	{@render children()}
	{#if count !== null}
		<span class="text-sm font-normal text-muted-foreground tabular-nums">{count}</span>
	{/if}
	{#if sum}
		<span class="truncate text-sm tabular-nums">{sum}</span>
	{/if}
	<Separator decorative class="flex-1" />
</SectionTitle>
