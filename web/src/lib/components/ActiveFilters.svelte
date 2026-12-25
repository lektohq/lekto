<script lang="ts">
	import { formatNumber } from '#lib/i18n.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { dropChip, filterChips, type FilterChip, type LensName } from '#lib/filter-chips.ts';
	import { NO_FILTERS, isFiltered, type Filters } from '#lib/filters.ts';
	import ChosenFilterChip from '#lib/components/ChosenFilterChip.svelte';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { stillHere } from '#lib/still-here.ts';
	import Chip from '#lib/components/Chip.svelte';
	import ListChecks from '@lucide/svelte/icons/list-checks';

	// What narrows the list, each as a chip that lets it go, and a reset; nothing while nothing
	// is chosen. Each chip as in the rows of the filter bar (`ChosenFilterChip`). `readonly`: the chips
	// only (what a lens keeps). The words of a search have no chip: they stand in the search
	// field, whose X ends the search. Without `values` only the chip of a
	// selection: the filter bar beside the list shows the values itself (web/DESIGN.md, "Filter bar").
	let {
		filters,
		lookup,
		onchange,
		selection = 0,
		onclearselection,
		readonly = false,
		values = true,
		lenses = []
	}: {
		filters: Filters;
		lookup: Lookup;
		/** Done once `filters` hold them. */
		onchange?: (filters: Filters) => unknown;
		/** How many documents a link selected (`lib/selection.ts`); its chip stands first. */
		selection?: number;
		onclearselection?: () => void;
		readonly?: boolean;
		/** The chosen values and the reset too, not only a selection's chip. */
		values?: boolean;
		/** The user's lenses, which a condition may name. */
		lenses?: readonly LensName[];
	} = $props();

	const chips = $derived(values ? filterChips(filters, lookup, lenses) : []);
	const here = stillHere();
	async function remove(chip: FilterChip) {
		const still = here();
		try {
			await dropChip(
				chip,
				() => (still() ? filters : null),
				(next) => onchange?.(next)
			);
		} catch (error) {
			reportError(error);
		}
	}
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
			<ChosenFilterChip {chip} onremove={readonly ? undefined : () => void remove(chip)} />
		{/each}
		{#if values && !readonly && isFiltered(filters)}
			<Button variant="ghost" size="sm" onclick={() => onchange?.(NO_FILTERS)}>
				{m.filter_reset()}
			</Button>
		{/if}
	</div>
{/if}
