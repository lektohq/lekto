<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { Snippet } from 'svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import UsageCount, { type Unit, usageLabel } from '#lib/components/UsageCount.svelte';
	import { formatNumber } from '#lib/i18n.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	export interface Usage {
		count: number | null | undefined;
		href: string;
		unit?: Unit;
	}

	// A row of a master data list. On a phone the whole row is a button that opens the editor:
	// its usage as a bare number (the last of `usage`) and a chevron, no other buttons. Wider,
	// the usage links to where it is listed and a pencil, in a column of its own behind a line,
	// opens the editor (an eye, `viewing`, where it opens only to be read). `before` stands
	// outside the button (a tree's chevron), `lead` before the content (avatar, icon). With
	// `columns` (contacts, types, fields) its parts line up from row to row: every row as high as one of
	// two lines (64 px on a desktop, 68 narrower, 72 on a phone), the usage in a column of one
	// width.
	let {
		onopen,
		editLabel,
		viewing = false,
		pressed,
		usage = [],
		before,
		lead,
		columns = false,
		children,
		class: className
	}: {
		onopen: () => void;
		editLabel: string;
		/** The person may not change the item: its editor only shows it. */
		viewing?: boolean;
		/** On a phone, while a tap chooses the row: whether it is chosen (`editLabel` then names it). */
		pressed?: boolean;
		usage?: Usage[];
		before?: Snippet;
		lead?: Snippet;
		columns?: boolean;
		children: Snippet;
		class?: string;
	} = $props();

	const last = $derived(usage.at(-1));
</script>

{#if phone.current}
	<li class={cn('flex items-center', className)} data-row>
		{@render before?.()}
		<button
			type="button"
			class={cn(
				'flex min-w-0 flex-1 items-center gap-3 py-2.5 pr-3 text-left transition-colors hover:bg-panel focus-visible:bg-panel focus-visible:-outline-offset-2',
				columns ? 'min-h-18' : 'min-h-14',
				before ? 'pl-1' : 'pl-4'
			)}
			aria-label={pressed === undefined ? undefined : editLabel}
			aria-pressed={pressed}
			onclick={onopen}
		>
			{@render lead?.()}
			<span class="flex min-w-0 flex-1 flex-col items-start gap-1">{@render children()}</span>
			{#if last && last.count !== null && last.count !== undefined}
				<span class="shrink-0 text-sm text-muted-foreground tabular-nums" aria-hidden="true">
					{formatNumber(last.count)}
				</span>
				<span class="sr-only">{usageLabel(last.count, last.unit)}</span>
			{/if}
			<ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
		</button>
	</li>
{:else}
	<li
		class={cn(
			'flex items-center gap-3 py-2 pr-2',
			columns && 'min-h-17 lg:min-h-16',
			before ? 'pl-2' : 'pl-4',
			className
		)}
		data-row
	>
		{@render before?.()}
		{@render lead?.()}
		<div class="flex min-w-0 flex-1 flex-col items-start gap-1">{@render children()}</div>
		{#if usage.length > 0}
			<span
				class={cn(
					'flex shrink-0 items-center text-sm text-muted-foreground',
					columns && 'min-w-36 justify-end'
				)}
			>
				{#each usage as entry, index (index)}
					{#if index > 0}<span aria-hidden="true">·</span>{/if}
					<UsageCount count={entry.count} href={entry.href} unit={entry.unit} />
				{/each}
			</span>
		{/if}
		<EditButton label={editLabel} {viewing} onclick={onopen} />
	</li>
{/if}
