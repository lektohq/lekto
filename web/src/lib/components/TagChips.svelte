<script lang="ts">
	import TagChip from '#lib/components/TagChip.svelte';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { documentChips } from '#lib/tags.ts';
	import { cn } from '#lib/utils.ts';

	// The shown topic and tags of a document, each by its own name with the path as tooltip
	// (and, where `interactive`, on a tap): the topic square and first, the tags round. The
	// groups of its contact and type stand next to them (`NamesLine`, `GroupChips`).
	let {
		document,
		lookup,
		interactive = false,
		size = 'sm',
		class: className
	}: {
		document: { tag_ids: readonly string[]; topic_id?: string | null };
		lookup: Lookup | null;
		interactive?: boolean;
		size?: 'sm' | 'md';
		class?: string;
	} = $props();

	const chips = $derived(lookup ? documentChips(lookup.tags, document) : []);
</script>

{#if chips.length > 0}
	<span class={cn('flex min-w-0 flex-wrap gap-1', className)}>
		{#each chips as { tag, look } (tag.id)}<TagChip {tag} {look} {interactive} {size} />{/each}
	</span>
{/if}
