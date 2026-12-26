<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { systemHref } from '#lib/addresses.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import ChannelLines from '#lib/components/system/ChannelLines.svelte';
	import ChannelStatus from '#lib/components/system/ChannelStatus.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import type { StatusTone } from '#lib/intake-channels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { Reason } from '#lib/reasons.ts';

	// The head of an intake channel's page, a mailbox's and a folder's alike: the way back to
	// the intake channels, its name, "Bearbeiten", the next run at once while it runs
	// ("Jetzt abrufen", "Jetzt einlesen") and delete; under it the state of its runs, "Pausiert"
	// and its lines (`ChannelLines`). Before the channel is there only its kind's name.
	let {
		title,
		channel,
		runLabel,
		running,
		deleteLabel,
		onrun,
		onedit,
		ondelete
	}: {
		title: string;
		/** The channel once loaded: whether it is paused and whether it runs, the state of its
		 * runs, its lines. */
		channel: {
			enabled: boolean;
			ready: boolean;
			status: { tone: StatusTone; label: string };
			summary: string;
			error: Reason | null | undefined;
			cautions: { key: string; text: string }[];
		} | null;
		runLabel: string;
		running: boolean;
		deleteLabel: string;
		onrun: () => void;
		onedit: () => void;
		ondelete: () => void;
	} = $props();
</script>

<PageHeader {title} back={{ href: systemHref('intake'), label: m.system_tab_intake() }}>
	{#snippet actions()}
		{#if channel}
			<Button variant="outline" onclick={onedit}>
				<Pencil aria-hidden="true" />
				{m.edit_do()}
			</Button>
			{#if channel.ready}
				<Button variant="outline" disabled={running} onclick={onrun}>
					<RefreshCw aria-hidden="true" />
					{runLabel}
				</Button>
			{/if}
			<IconButton label={deleteLabel} onclick={ondelete}>
				<Trash2 aria-hidden="true" />
			</IconButton>
		{/if}
	{/snippet}
	{#snippet below()}
		{#if channel}
			<span class="mt-1 flex flex-wrap items-center gap-2">
				<ChannelStatus status={channel.status} />
				{#if !channel.enabled}<Badge variant="muted">{m.mailbox_paused()}</Badge>{/if}
			</span>
			<ChannelLines summary={channel.summary} error={channel.error} cautions={channel.cautions} />
		{/if}
	{/snippet}
</PageHeader>
