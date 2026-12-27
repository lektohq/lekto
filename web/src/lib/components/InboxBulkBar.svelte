<script lang="ts">
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import X from '@lucide/svelte/icons/x';
	import { MAX_CHOSEN, MAX_DOCUMENTS, bulkDocuments } from '#lib/bulk.ts';
	import type { BulkAction, BulkRun } from '#lib/bulk.svelte.ts';
	import BulkHint from '#lib/components/BulkHint.svelte';
	import BulkReprocessDialog from '#lib/components/BulkReprocessDialog.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import SelectionChooser from '#lib/components/SelectionChooser.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';

	// The selection bar of the inbox (web/DESIGN.md, "Inbox"): an X that ends the mode, what to
	// choose at once (the documents loaded, every one under the tab, none), how many are chosen
	// and the one action, "Neu verarbeiten …". Nothing is decided here.
	let {
		tab,
		count,
		all,
		total,
		run,
		start,
		onloaded,
		onall,
		onclear,
		onend
	}: {
		/** The tab's name. */
		tab: string;
		/** How many documents are chosen. */
		count: number;
		/** Every document under the tab is, also those not loaded yet. */
		all: boolean;
		/** How many stand under the tab where the loaded ones are not the way to all, else null. */
		total: number | null;
		run: BulkRun;
		/** Starts the action on the choice. */
		start: (action: BulkAction) => Promise<void>;
		onloaded: () => void;
		onall: () => void;
		onclear: () => void;
		onend: () => void;
	} = $props();

	let reprocessing = $state(false);
	const tooMany = $derived(!all && count > MAX_CHOSEN);
	// More under the tab than one action takes: "Alle …" is not offered, the bar says why.
	const beyond = $derived(total !== null && total > MAX_DOCUMENTS);
</script>

{#snippet lead()}
	<IconButton label={m.bulk_mode_end()} onclick={onend}>
		<X aria-hidden="true" />
	</IconButton>
	{#if !phone.current}{@render chooser()}{/if}
{/snippet}

{#snippet chooser()}
	<SelectionChooser disabled={run.busy}>
		<DropdownMenu.Item onSelect={onloaded}>{m.bulk_select_loaded()}</DropdownMenu.Item>
		{#if total !== null && !beyond}
			<DropdownMenu.Item onSelect={onall}>
				{m.bulk_select_tab({ count: formatNumber(total), tab })}
			</DropdownMenu.Item>
		{/if}
		<DropdownMenu.Item disabled={count === 0} onSelect={onclear}>
			{m.bulk_select_none()}
		</DropdownMenu.Item>
		<DropdownMenu.Separator />
		<DropdownMenu.Item onSelect={onend}>{m.bulk_mode_end()}</DropdownMenu.Item>
	</SelectionChooser>
{/snippet}

{#snippet hint()}
	<BulkHint {run}>
		{#if all}
			{m.bulk_all_tab({ tab })}
		{:else if tooMany && beyond}
			{m.reason_bulk_too_many({ max: formatNumber(MAX_CHOSEN) })}
		{:else if tooMany}
			{m.bulk_chosen_limit({ max: formatNumber(MAX_CHOSEN) })}
		{:else if beyond}
			{m.bulk_tab_limit({ max: formatNumber(MAX_DOCUMENTS) })}
		{:else if count === 0 && !run.last}
			{m.bulk_tap_hint()}
		{/if}
	</BulkHint>
{/snippet}

{#snippet actions()}
	<Button
		variant="outline"
		size="sm"
		disabled={count === 0 || tooMany}
		busy={run.busy}
		onclick={() => (reprocessing = true)}
	>
		<RefreshCw aria-hidden="true" />
		{m.bulk_reprocess()}
	</Button>
{/snippet}

<SelectionBar
	count={m.selection_selected({ count: formatNumber(count) })}
	busy={run.busy}
	{lead}
	trail={phone.current && !run.operation ? chooser : undefined}
	hint={run.operation || run.last || all || tooMany || beyond || count === 0 ? hint : undefined}
	actions={run.operation ? undefined : actions}
/>

<BulkReprocessDialog bind:open={reprocessing} {count} documents={bulkDocuments(count)} {start} />
