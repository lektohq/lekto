<script lang="ts">
	import Chip from '#lib/components/Chip.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import type { FilterChip } from '#lib/filter-chips.ts';

	// A chosen value of the filters as the chip that lets it go (web/DESIGN.md, "Filter bar"),
	// the same in the rows of the filter bar and above the list (`ActiveFilters`): a tag, topic or
	// group its `TagChip`, a contact with its `ContactAvatar`, a type with its icon, the rest
	// `selected` (a group that is not known `outline`). Without `onremove` it only shows (what a
	// lens keeps).
	let {
		chip,
		size = 'md',
		onremove
	}: {
		chip: FilterChip;
		size?: 'sm' | 'md';
		onremove?: () => void;
	} = $props();
</script>

{#if chip.tag}
	<TagChip
		tag={chip.tag}
		group={chip.shape === 'outline'}
		topic={chip.shape === 'square'}
		{size}
		{onremove}
		removeLabel={chip.label}
	/>
{:else}
	<Chip
		variant={chip.shape === 'outline' ? 'outline' : 'selected'}
		{size}
		{onremove}
		removeLabel={chip.label}
	>
		{#snippet icon()}
			{#if chip.contact}
				<ContactAvatar contact={chip.contact} size="xs" class="-ml-1" />
			{:else if chip.icon !== undefined}
				<TypeIcon icon={chip.icon} class="size-3.5 shrink-0" />
			{/if}
		{/snippet}
		{chip.name}
	</Chip>
{/if}
