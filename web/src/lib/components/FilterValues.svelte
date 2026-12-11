<script lang="ts" module>
	export interface FilterValue {
		id: string;
		label: string;
		/** How many documents it would add or keep; null where none is known or shown. */
		count: number | null;
		/** A contact (its logo or initials) or a type (its icon) at the start of the row. */
		avatar: { contact: { name: string; logo?: { url: string } | null } } | { icon: string | null };
		/** What it belongs to, e.g. a contact's groups. */
		hint?: string;
	}
</script>

<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import Minus from '@lucide/svelte/icons/minus';
	import { untrack } from 'svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import FoldedGroup from '#lib/components/FoldedGroup.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import TypeAvatar from '#lib/components/TypeAvatar.svelte';
	import { ChoiceBox } from '#lib/components/ui/choice/index.ts';
	import { mostFirst } from '#lib/filter-values.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { matchesWords, searchWords, toggled } from '#lib/picking.ts';
	import { cn } from '#lib/utils.ts';

	// The values of a kind of the filters in its dialog (web/DESIGN.md, "Filter bar"): a row each
	// with its box, its avatar, its name, its count and a bar behind the row for how many it
	// holds, in two columns from `sm`. Those chosen when the list is shown stand first, then the
	// rest, each most first; those without documents in the choice fold away at the end
	// (`FoldedGroup`), unless chosen when it is shown. A choice moves no row while the list
	// stands. A search finds every value, folded or not. Without counts (while searching by
	// words) each part stands by name. Choices apply at once. With `excluded` a row has three
	// states, a tap moves it on (`onstep`: chosen → left out → neither): its box ticked, a dash in
	// the warning colour ("nicht" for a screen reader, `aria-checked="mixed"`), or empty.
	let {
		items,
		selected,
		onchange,
		excluded,
		onstep,
		label,
		searchLabel,
		folded
	}: {
		items: readonly FilterValue[];
		selected: readonly string[];
		/** Two states: the chosen after a tap. */
		onchange?: (next: string[]) => void;
		/** Three states: the values left out, and a tap on `id`. */
		excluded?: readonly string[];
		onstep?: (id: string) => void;
		/** The name of the list: "Kontakte in Versicherung". */
		label: string;
		searchLabel: string;
		/** What the folded ones are, as `FoldedGroup` says it: count in words, and a hint. */
		folded: { count: (count: number) => string; hint: string };
	} = $props();

	const id = $props.id();
	let query = $state('');
	let openRest = $state(false);

	// The values chosen or left out when the list is shown, kept while it stands.
	const first = new Set(untrack(() => [...selected, ...(excluded ?? [])]));
	const sorted = $derived(
		items.toSorted((a, b) => Number(first.has(b.id)) - Number(first.has(a.id)) || mostFirst(a, b))
	);
	const words = $derived(searchWords(query));
	const found = $derived(sorted.filter((item) => matchesWords(item.label, words)));
	// Folded: a count of nothing, unless chosen when the list is shown; nothing folds while a
	// search stands.
	const quiet = (item: FilterValue) => item.count === 0 && !first.has(item.id);
	const shown = $derived(words ? found : found.filter((item) => !quiet(item)));
	const rest = $derived(words ? [] : found.filter(quiet));
	const most = $derived(Math.max(1, ...items.map((item) => item.count ?? 0)));
</script>

{#snippet inner(item: FilterValue)}
	{#if item.count}
		<span
			aria-hidden="true"
			class="absolute inset-y-1 left-0 rounded-lg bg-secondary"
			style:width={`${Math.round((item.count / most) * 100)}%`}
		></span>
	{/if}
	{#if onstep}
		{@const on = selected.includes(item.id)}
		{@const left = excluded?.includes(item.id) ?? false}
		<!-- Drawn as `ChoiceBox` is (web/DESIGN.md, "Checkboxes"), with a third state. -->
		<span
			aria-hidden="true"
			class={cn(
				'relative grid size-4 shrink-0 place-content-center rounded-xs border transition-colors',
				on
					? 'border-primary bg-primary text-primary-foreground'
					: left
						? 'border-destructive bg-destructive/10 text-destructive'
						: 'border-input bg-card dark:bg-input/30'
			)}
		>
			{#if on}<Check class="size-3" strokeWidth={3} />{:else if left}<Minus
					class="size-3"
					strokeWidth={3}
				/>{/if}
		</span>
	{:else}
		<ChoiceBox
			class="relative"
			checked={selected.includes(item.id)}
			onchange={(event) => onchange?.(toggled(selected, item.id, event.currentTarget.checked))}
		/>
	{/if}
	{#if 'contact' in item.avatar}
		<ContactAvatar contact={item.avatar.contact} class="relative" />
	{:else}
		<TypeAvatar icon={item.avatar.icon} class="relative size-6 [&_svg]:size-3.5" />
	{/if}
	<span class="relative flex min-w-0 flex-1 flex-col text-left">
		<span class="truncate">
			{#if excluded?.includes(item.id)}<span class="sr-only">{m.filter_not()}</span>{/if}
			{item.label}
		</span>
		{#if item.hint}
			<span class="truncate text-xs text-muted-foreground">{item.hint}</span>
		{/if}
	</span>
	{#if item.count !== null}
		<span class="relative shrink-0 text-xs text-muted-foreground tabular-nums">
			{formatNumber(item.count)}
		</span>
	{/if}
{/snippet}

{#snippet row(item: FilterValue)}
	<li>
		{#if onstep}
			<button
				type="button"
				role="checkbox"
				aria-checked={selected.includes(item.id)
					? 'true'
					: excluded?.includes(item.id)
						? 'mixed'
						: 'false'}
				class="relative flex min-h-10 w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 text-sm hover:bg-secondary focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-hidden max-sm:min-h-12"
				onclick={() => onstep(item.id)}
			>
				{@render inner(item)}
			</button>
		{:else}
			<label
				class="relative flex min-h-10 cursor-pointer items-center gap-2.5 rounded-lg px-2 text-sm hover:bg-secondary max-sm:min-h-12"
			>
				{@render inner(item)}
			</label>
		{/if}
	</li>
{/snippet}

<div class="flex flex-col gap-2">
	{#if items.length > 5}
		<SearchField bind:value={query} label={searchLabel} />
	{/if}
	<div class="flex flex-col gap-1" role="group" aria-labelledby="{id}-label">
		<span id="{id}-label" class="text-xs text-muted-foreground">{label}</span>
		<ul class="grid gap-x-4 sm:grid-cols-2">
			{#each shown as item (item.id)}
				{@render row(item)}
			{/each}
		</ul>
		{#if rest.length > 0}
			<FoldedGroup bind:open={openRest} count={folded.count(rest.length)} hint={folded.hint}>
				<ul class="grid gap-x-4 sm:grid-cols-2">
					{#each rest as item (item.id)}
						{@render row(item)}
					{/each}
				</ul>
			</FoldedGroup>
		{/if}
	</div>
</div>
