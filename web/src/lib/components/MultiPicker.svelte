<script lang="ts">
	import { FIELD_FRAME } from '#lib/components/ui/field-look.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { matchesWords, searchWords, toggled } from '#lib/picking.ts';
	import { cn } from '#lib/utils.ts';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import Chip from '#lib/components/Chip.svelte';
	import SearchField from '#lib/components/SearchField.svelte';

	export interface PickerOption {
		value: string;
		label: string;
	}

	// Several values from a list: chosen ones as chips, the rest as checkboxes with a filter.
	// Chosen values missing from the list (deleted, no longer visible) stay until removed.
	let {
		options,
		selected,
		onchange,
		label,
		invalid = false,
		id,
		max,
		full
	}: {
		options: readonly PickerOption[];
		selected: readonly string[];
		onchange: (selected: string[]) => void;
		label: string;
		invalid?: boolean;
		id?: string;
		/** The most values the API takes: once chosen, the others cannot be. */
		max?: number;
		/** What says so then ("Höchstens 20 Ordner."). */
		full?: string;
	} = $props();

	let query = $state('');
	const labelOf = (value: string) =>
		options.find((option) => option.value === value)?.label ?? m.rule_unknown();
	// The API keeps repeated values of a list; they show as one chip and go together.
	const chips = $derived([...new Set(selected)]);
	const words = $derived(searchWords(query));
	const shown = $derived(options.filter((option) => matchesWords(option.label, words)));
	const reached = $derived(max !== undefined && chips.length >= max);

	function toggle(value: string, on: boolean) {
		onchange(toggled(selected, value, on));
	}
</script>

<div
	{id}
	role="group"
	aria-label={label}
	class={cn(
		FIELD_FRAME,
		'flex-col items-stretch p-2 text-foreground',
		invalid && 'border-destructive'
	)}
>
	<div class="flex flex-wrap gap-1.5">
		{#each chips as value (value)}
			<Chip
				removeLabel={m.rule_remove_value({ name: labelOf(value) })}
				onremove={() => toggle(value, false)}
			>
				{labelOf(value)}
			</Chip>
		{:else}
			<span class="px-1 text-sm text-muted-foreground">{m.rule_nothing_chosen()}</span>
		{/each}
	</div>
	{#if reached && full}<p class="px-1 text-xs text-muted-foreground">{full}</p>{/if}
	{#if options.length > 6}
		<SearchField bind:value={query} label={m.rule_filter()} />
	{/if}
	<ul class="flex max-h-44 flex-col overflow-y-auto">
		{#each shown as option (option.value)}
			<li>
				<label
					class="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-secondary has-disabled:cursor-not-allowed has-disabled:text-muted-foreground has-disabled:hover:bg-transparent max-sm:min-h-11"
				>
					<ChoiceBox
						checked={selected.includes(option.value)}
						disabled={reached && !selected.includes(option.value)}
						onchange={(event) => toggle(option.value, event.currentTarget.checked)}
					/>
					<span class="min-w-0 break-words">{option.label}</span>
				</label>
			</li>
		{/each}
	</ul>
</div>
