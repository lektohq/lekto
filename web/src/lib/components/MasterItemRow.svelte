<script lang="ts" generics="C extends { id: string }">
	import type { Snippet } from 'svelte';
	import CutText from '#lib/components/CutText.svelte';
	import FactLine, { type Fact } from '#lib/components/FactLine.svelte';
	import MasterRow, { type Usage } from '#lib/components/MasterRow.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import { desktop } from '#lib/desktop.svelte.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';

	// The row of a contact, a type or a field (web/DESIGN.md, "Master data tabs"): `lead` (its
	// avatar or tile), its name and under it what it is (`about`); its chips (`chip`: its groups,
	// the types it applies to), the first ones and how many more (`rest` names those in the
	// tooltip); what else it holds (`facts`). On a desktop chips and facts stand in columns of
	// their own that line up from row to row, as wide as the list says (`chipsWidth`,
	// `factsWidth`); narrower all of it in the line under the name; on a phone the first chip and
	// what it is.
	let {
		name,
		about,
		facts,
		chips,
		chip,
		rest,
		noChips,
		chipsWidth,
		factsWidth,
		lead,
		viewing,
		usage,
		onopen
	}: {
		name: string;
		about: string | null;
		facts: Fact[];
		chips: C[];
		chip: Snippet<[C]>;
		rest: (chips: C[]) => string;
		/** In place of the chips on a desktop, where an item without any is worth a word. */
		noChips?: string;
		chipsWidth: string;
		factsWidth: string;
		lead: Snippet;
		/** The person may not change the item: its editor only shows it. */
		viewing: boolean;
		usage: Usage;
		onopen: () => void;
	} = $props();
</script>

{#snippet some(room: number)}
	{#each chips.slice(0, room) as each (each.id)}{@render chip(each)}{/each}
	{#if chips.length > room}
		<Tip text={rest(chips.slice(room))}>
			{#snippet children(props)}
				<span {...props} class="shrink-0 text-xs">
					{m.master_groups_more({ count: formatNumber(chips.length - room) })}
				</span>
			{/snippet}
		</Tip>
	{/if}
{/snippet}

<!-- The first chips in a line with other words, which they leave room for. -->
{#snippet inLine(room: number)}
	{#if chips.length > 0}
		<span class="flex max-w-2/3 shrink-0 items-center gap-1.5">{@render some(room)}</span>
	{/if}
{/snippet}

<MasterRow
	columns
	{onopen}
	editLabel={viewing ? m.master_view({ name }) : m.master_edit({ name })}
	{viewing}
	usage={[usage]}
	{lead}
>
	{#if phone.current}
		<span class="line-clamp-2 max-w-full break-words">{name}</span>
		{#if chips.length > 0 || about}
			<span class="flex min-h-6 w-full min-w-0 items-center gap-1.5 text-sm text-muted-foreground">
				{@render inLine(1)}
				{#if about}<span class="min-w-0 truncate">{about}</span>{/if}
			</span>
		{/if}
	{:else if desktop.current}
		<span class="flex w-full min-w-0 items-center gap-3">
			<span class="flex min-w-0 flex-1 flex-col gap-1">
				<CutText text={name} class="truncate" />
				{#if about}<span class="truncate text-sm text-muted-foreground">{about}</span>{/if}
			</span>
			<span class={['flex shrink-0 items-center gap-1.5 overflow-hidden', chipsWidth]}>
				{#if chips.length === 0 && noChips}
					<span class="truncate text-sm text-muted-foreground">{noChips}</span>
				{/if}
				{@render some(2)}
			</span>
			<span class={['shrink-0 truncate text-sm text-muted-foreground', factsWidth]}>
				<FactLine {facts} />
			</span>
		</span>
	{:else}
		<CutText text={name} class="w-full truncate" />
		{#if chips.length > 0 || about || facts.length > 0}
			<span class="flex min-h-6 w-full min-w-0 items-center gap-2 text-sm text-muted-foreground">
				{@render inLine(2)}
				<span class="min-w-0 truncate">
					<FactLine facts={about ? [{ text: about }, ...facts] : facts} />
				</span>
			</span>
		{/if}
	{/if}
</MasterRow>
