<script lang="ts">
	import type { Snippet } from 'svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import { Separator } from '#lib/components/ui/separator/index.ts';

	// The title of a group of the documents list: a month, a contact, how soon a deadline is;
	// and of the inbox: what is to be done (web/DESIGN.md, "Sticky heads", "Inbox"). It sticks
	// below the header where the page says (`--group-top`) until the next group's title pushes
	// it away; on a desktop the tools stand over the end of its line there. As high as a
	// button, it takes no more room in the list than a title of its size (`-my-2`).
	let {
		count = null,
		tone = null,
		icon,
		children
	}: {
		/** How many documents the group holds, where the page names it (a lens, the inbox). */
		count?: string | null;
		/** A deadline passed (`overdue`) or near (`soon`); the inbox's red (`intervene`), yellow
		 * (`review`) or new (`new`) groups. */
		tone?: 'overdue' | 'soon' | 'intervene' | 'review' | 'new' | null;
		/** The mark before the words: the inbox's lane icon. */
		icon?: Snippet;
		children: Snippet;
	} = $props();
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
	{#if icon}<span class="-mr-1 flex shrink-0 items-center">{@render icon()}</span>{/if}
	{@render children()}
	{#if count !== null}
		<span class="text-sm font-normal text-muted-foreground tabular-nums">{count}</span>
	{/if}
	<Separator decorative class="flex-1" />
</SectionTitle>
