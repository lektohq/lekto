<script lang="ts">
	// Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
	import MessageSquarePlus from '@lucide/svelte/icons/message-square-plus';
	import { onMount } from 'svelte';
	import { BASE } from '#lib/base.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Figure from '#lib/components/overview/Figure.svelte';
	import Tile from '#lib/components/overview/Tile.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { countByKind, listProposals, PROPOSAL_KINDS, type ProposalKind } from '#lib/proposals.ts';

	// The open proposals on the overview, for who may create a kind of them (the page decides):
	// how many, and a chip per kind with any; shown also with none, like the inbox. Again when
	// a proposal changes and on a reconnect.
	let counts = $state<Record<ProposalKind, number> | null>(null);
	let problem = $state<string | null>(null);

	const CHIP: Record<ProposalKind, [() => string, (inputs: { count: string }) => string]> = {
		contact: [m.proposals_count_contacts_one, m.proposals_count_contacts],
		document_type: [m.proposals_count_types_one, m.proposals_count_types],
		tag: [m.proposals_count_tags_one, m.proposals_count_tags]
	};

	const newest = latest();
	async function load() {
		const current = newest();
		try {
			const open = await listProposals();
			if (!current()) return;
			counts = countByKind(open);
			problem = null;
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	$effect(() => {
		void events.generation;
		void load();
	});
	onMount(() => events.on('proposal.changed', () => void load()));

	const total = $derived(
		counts ? PROPOSAL_KINDS.reduce((sum, kind) => sum + (counts?.[kind] ?? 0), 0) : 0
	);

	function chip(kind: ProposalKind, count: number): string {
		const [one, many] = CHIP[kind];
		return count === 1 ? one() : many({ count: formatNumber(count) });
	}
</script>

<Tile
	title={m.master_proposals()}
	icon={MessageSquarePlus}
	href={`${BASE}/admin/master-data?tab=proposals`}
	go={m.overview_proposals_go()}
>
	{#if problem}
		<div class="relative z-10"><LoadProblem {problem} onretry={load} /></div>
	{:else if !counts}
		<Skeleton class="h-9 w-24" />
	{:else}
		<Figure count={total} label={m.overview_proposals_open()} />
		{#if total > 0}
			<span class="flex flex-wrap gap-1.5">
				{#each PROPOSAL_KINDS as kind (kind)}
					{#if counts[kind] > 0}
						<Badge variant="muted">{chip(kind, counts[kind])}</Badge>
					{/if}
				{/each}
			</span>
		{/if}
	{/if}
</Tile>
