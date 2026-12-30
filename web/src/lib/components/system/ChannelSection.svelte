<script lang="ts" module>
	import type { StatusTone } from '#lib/intake-channels.ts';
	import type { Reason } from '#lib/reasons.ts';

	/** What a channel's row says: where its name leads, the state of its runs, its lines, and
	 * the names of its switch and its pencil. */
	export interface ChannelRow {
		href: string;
		openLabel: string;
		status: { tone: StatusTone; label: string };
		summary: string;
		error: Reason | null | undefined;
		cautions: { key: string; text: string }[];
		switchLabel: string;
		editLabel: string;
	}
</script>

<script lang="ts" generics="T extends { id: string; name: string; enabled: boolean }">
	import Plus from '@lucide/svelte/icons/plus';
	import EditButton from '#lib/components/EditButton.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import ListRow from '#lib/components/ListRow.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import ChannelLines from '#lib/components/system/ChannelLines.svelte';
	import ChannelStatus from '#lib/components/system/ChannelStatus.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';

	// One kind of intake channel in the tab "Eingangskanäle" (mailboxes, folders): its title
	// with what it is behind the info button, "Neu", then one row each: its name (it opens its
	// page) with the state of its runs, its lines, the switch that pauses it and the pencil that
	// opens its dialog.
	let {
		id,
		newButton = $bindable(null),
		title,
		info,
		newLabel,
		none,
		channels,
		problem,
		busy,
		row,
		onretry,
		oncreate,
		onswitch,
		onedit
	}: {
		/** Of its heading. */
		id: string;
		/** The button that makes a new one. */
		newButton?: HTMLElement | null;
		title: string;
		info: string;
		newLabel: string;
		none: string;
		/** Null while they load. */
		channels: T[] | null;
		problem: string | null;
		/** The channels being switched. */
		busy: ReadonlySet<string>;
		row: (channel: T) => ChannelRow;
		onretry: () => void;
		/** Without it, no button for a new one (who may not make one). */
		oncreate?: () => void;
		onswitch: (channel: T, enabled: boolean) => void;
		onedit: (channel: T) => void;
	} = $props();
</script>

<section class="flex flex-col gap-3" aria-labelledby={id}>
	<div class="flex flex-wrap items-center justify-between gap-2">
		<SectionTitle size="card" {id} tip={{ name: title, text: info }}>{title}</SectionTitle>
		{#if oncreate}
			<Button bind:ref={newButton} onclick={oncreate}>
				<Plus aria-hidden="true" />
				{newLabel}
			</Button>
		{/if}
	</div>

	{#if problem}<LoadProblem {problem} {onretry} />{/if}
	{#if !channels}
		{#if !problem}<Loading />{/if}
	{:else if channels.length === 0}
		<EmptyNote>{none}</EmptyNote>
	{:else}
		<ul class="flex flex-col gap-2">
			{#each channels as channel (channel.id)}
				{const texts = $derived(row(channel))}
				<ListRow name={channel.name} href={texts.href} label={texts.openLabel}>
					{#snippet badges()}<ChannelStatus status={texts.status} />{/snippet}
					{#snippet lines()}
						<ChannelLines summary={texts.summary} error={texts.error} cautions={texts.cautions} />
					{/snippet}
					{#snippet controls()}
						<Switch
							bind:checked={() => channel.enabled, (enabled) => onswitch(channel, enabled)}
							disabled={busy.has(channel.id)}
							aria-label={texts.switchLabel}
						/>
						<EditButton label={texts.editLabel} onclick={() => onedit(channel)} />
					{/snippet}
				</ListRow>
			{/each}
		</ul>
	{/if}
</section>
