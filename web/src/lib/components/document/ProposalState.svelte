<script lang="ts">
	import Clock from '@lucide/svelte/icons/clock';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { formatDate } from '#lib/i18n.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { proposerAt, type Proposal } from '#lib/proposals.ts';
	import { session } from '#lib/session.svelte.ts';

	// Where a name proposed for this document stands (web/DESIGN.md, "What the signals propose"):
	// open, "vorgeschlagen" (`note`, `Clock`) with who proposed it and when, and that it waits; or
	// rejected, "verworfen" (`red`) with who rejected it and when, and the note in a box. `name`
	// false leaves the name out (it stands before, as a candidate's).
	let {
		proposal,
		document,
		users,
		name = true
	}: {
		proposal: Proposal;
		document: string;
		users: readonly UserName[];
		name?: boolean;
	} = $props();

	const by = $derived(proposerAt(proposal, document, users, session.user?.id));
	const day = (value: string | null | undefined) =>
		value ? formatDate(value, { dateStyle: 'medium' }) : '';
</script>

<span class="flex min-w-0 flex-col gap-1">
	<span class="flex flex-wrap items-center gap-2">
		{#if name}<span class="font-medium">{proposal.name}</span>{/if}
		{#if proposal.status === 'rejected'}
			<Badge variant="red">{m.proposal_state_rejected()}</Badge>
		{:else}
			<Badge variant="note"><Clock aria-hidden="true" />{m.proposal_state_open()}</Badge>
		{/if}
	</span>
	{#if proposal.status === 'rejected'}
		{@const decider = userName(users, proposal.decided_by)}
		{#if proposal.note}
			<span class="text-xs text-muted-foreground">
				{m.proposal_rejected_by({ name: decider, date: day(proposal.decided_at) })}
			</span>
			<span class="rounded-lg bg-muted px-2.5 py-1.5 text-sm break-words">{proposal.note}</span>
		{:else}
			<span class="text-xs text-muted-foreground">
				{m.proposal_rejected_silently({ name: decider, date: day(proposal.decided_at) })}
			</span>
		{/if}
	{:else}
		<span class="text-xs text-muted-foreground">
			{by.mine
				? m.proposal_waits_mine({ date: day(by.at) })
				: m.proposal_waits({ name: by.name, date: day(by.at) })}
		</span>
	{/if}
</span>
