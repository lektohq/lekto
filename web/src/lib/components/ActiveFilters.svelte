<script lang="ts">
	import { formatNumber } from '#lib/i18n.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { filterChips } from '#lib/filter-chips.ts';
	import { NO_FILTERS, isFiltered, type Filters } from '#lib/filters.ts';
	import TagChip from '#lib/components/TagChip.svelte';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import Chip from '#lib/components/Chip.svelte';
	import ListChecks from '@lucide/svelte/icons/list-checks';

	// What narrows the list, each as a chip that lets it go, and a reset; nothing while nothing
	// is chosen. Tags, topics and groups are their chips as everywhere (`TagChip`: colour and
	// icon, a topic square, a group outlined); the rest is brand-coloured. `readonly`: the chips
	// only (what a lens keeps). The words of a search have no chip: they stand in the search
	// field, whose X ends the search (Tobi, 11.11.2026). Without `values` only the chip of a
	// selection: the filter bar beside the list shows the values itself (web/DESIGN.md, "Filter bar").
	let {
		filters,
		lookup,
		onchange,
		selection = 0,
		onclearselection,
		readonly = false,
		values = true
	}: {
		filters: Filters;
		lookup: Lookup;
		onchange?: (filters: Filters) => void;
		/** How many documents a link selected (`lib/selection.ts`); its chip stands first. */
		selection?: number;
		onclearselection?: () => void;
		readonly?: boolean;
		/** The chosen values and the reset too, not only a selection's chip. */
		values?: boolean;
	} = $props();

	const chips = $derived(values ? filterChips(filters, lookup) : []);
</script>

{#if (values && isFiltered(filters)) || selection > 0}
	<div class="flex flex-wrap items-center gap-2" role="group" aria-label={m.filters_active()}>
		{#if selection > 0}
			<Chip variant="selected" onremove={onclearselection} removeLabel={m.selection_chip_remove()}>
				{#snippet icon()}
					<ListChecks class="size-3.5 shrink-0" aria-hidden="true" />
				{/snippet}
				{m.selection_chip({ count: formatNumber(selection) })}
			</Chip>
		{/if}
		{#each chips as chip (chip.key)}
			{#if chip.tag}
				<TagChip
					tag={chip.tag}
					group={chip.shape === 'outline'}
					topic={chip.shape === 'square'}
					onremove={readonly ? undefined : () => onchange?.({ ...filters, ...chip.without })}
					removeLabel={chip.label}
				/>
			{:else}
				<Chip
					variant={chip.shape === 'outline' ? 'outline' : 'selected'}
					onremove={readonly ? undefined : () => onchange?.({ ...filters, ...chip.without })}
					removeLabel={chip.label}
				>
					{chip.name}
				</Chip>
			{/if}
		{/each}
		{#if values && !readonly && isFiltered(filters)}
			<Button variant="ghost" size="sm" onclick={() => onchange?.(NO_FILTERS)}>
				{m.filter_reset()}
			</Button>
		{/if}
	</div>
{/if}
