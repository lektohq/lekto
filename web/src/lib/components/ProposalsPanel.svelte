<script lang="ts">
	// Why it is built so: `.knowledge/plans/roles-and-proposals.md`.
	import Plus from '@lucide/svelte/icons/plus';
	import { onMount, untrack } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import RejectProposalDialog from '#lib/components/RejectProposalDialog.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import type { SimpleKind } from '#lib/masterdata-api.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import type { UserName } from '#lib/masterdata.svelte.ts';
	import { nameKey } from '#lib/name-key.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import {
		countByKind,
		decidedKinds,
		kindLabel,
		listProposals,
		proposers,
		type Proposal,
		type ProposalKind
	} from '#lib/proposals.ts';
	import { session } from '#lib/session.svelte.ts';

	// The tab "Vorschläge" of the master data (docs/use/master-data.md, "Proposals"): the names
	// proposed by who may not create them, of the kinds the user may create, the latest first;
	// narrowed by kind and the page's search. A table on a desktop (web/DESIGN.md, "Tables"),
	// rows on a phone. "Anlegen …" opens the kind's dialog with the name, and once it is made
	// Lekto sets it in the proposal's documents; "Verwerfen" asks for a note to who proposed it.
	// A name that exists already (an alias, one renamed to it: `exists`) says so and is left to
	// be rejected, with a note that names it.
	// It loads again when a proposal changes (`proposal.changed`) and after a dialog saved.
	let { query = '' }: { query?: string } = $props();

	const KIND_OF: Record<ProposalKind, SimpleKind> = {
		contact: 'contacts',
		document_type: 'document-types',
		tag: 'tags'
	};
	const SEGMENT: Record<ProposalKind, () => string> = {
		contact: m.proposals_contacts,
		document_type: m.proposals_types,
		tag: m.proposals_tags
	};
	const SEGMENT_SHORT: Record<ProposalKind, () => string> = {
		contact: m.proposals_contacts,
		document_type: m.proposals_types_short,
		tag: m.proposals_tags
	};

	let proposals = $state<Proposal[] | null>(null);
	let users = $state<UserName[]>([]);
	let problem = $state<string | null>(null);
	let kind = $state<'' | ProposalKind>('');
	let rejecting = $state<Proposal | null>(null);
	let asking = $state(false);

	const kinds = $derived(decidedKinds((right) => session.may(right)));
	const counts = $derived(countByKind(proposals ?? []));
	const found = $derived.by(() => {
		const words = nameKey(query.trim());
		return (proposals ?? []).filter(
			(item) => (!kind || item.kind === kind) && (!words || nameKey(item.name).includes(words))
		);
	});

	const newest = latest();
	async function load() {
		const current = newest();
		try {
			const [listed, named] = await Promise.all([
				listProposals(),
				users.length > 0 ? users : unwrap(api.GET('/api/v1/users'))
			]);
			if (!current()) return;
			proposals = listed;
			users = named;
			problem = null;
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	// Again after a dialog saved (wherever it was opened) and on a reconnect.
	$effect(() => {
		void masterDataDialogs.changed;
		void events.generation;
		untrack(() => void load());
	});
	onMount(() => events.on('proposal.changed', () => void load()));

	function create(proposal: Proposal) {
		void masterDataDialogs
			.create(KIND_OF[proposal.kind], proposal.name, { fromProposal: proposal.id })
			.then((made) => made && load());
	}

	function askReject(proposal: Proposal) {
		rejecting = proposal;
		asking = true;
	}

	function rejected(proposal: Proposal) {
		proposals = (proposals ?? []).filter((item) => item.id !== proposal.id);
	}

	function when(proposal: Proposal): string {
		const first = formatDate(proposal.created_at);
		const last = formatDate(proposal.proposed_at);
		return first === last ? first : m.proposals_when({ first, last });
	}

	function count(proposal: Proposal): string {
		const all = proposal.documents.length + proposal.documents_hidden;
		return all === 1 ? m.proposals_count_one() : m.proposals_count({ count: formatNumber(all) });
	}

	/** The documents besides the first one shown: how many more, and how many of them the user
	 * may not read; all of them when none can be read. */
	function more(proposal: Proposal): string {
		const hidden = proposal.documents_hidden;
		const others = proposal.documents.length - 1;
		if (others < 0) {
			return hidden === 1
				? m.proposals_hidden_one()
				: m.proposals_hidden({ count: formatNumber(hidden) });
		}
		if (hidden === 0) {
			if (others === 0) return '';
			return others === 1
				? m.proposals_others_one()
				: m.proposals_others({ count: formatNumber(others) });
		}
		if (others === 0) {
			return hidden === 1
				? m.proposals_more_one()
				: m.proposals_more({ count: formatNumber(hidden) });
		}
		return m.proposals_others_hidden({
			total: formatNumber(others + hidden),
			hidden: formatNumber(hidden)
		});
	}
</script>

{#snippet actions(proposal: Proposal, wide: boolean)}
	{#if !proposal.exists}
		<Button
			variant="outline"
			size="sm"
			class={wide ? 'flex-1' : ''}
			aria-label={m.proposals_create_named({ name: proposal.name })}
			onclick={() => create(proposal)}
		>
			<Plus aria-hidden="true" />
			{m.proposals_create()}
		</Button>
	{/if}
	<Button
		variant={proposal.exists ? 'outline' : 'ghost'}
		size="sm"
		class={wide ? 'flex-1' : ''}
		aria-label={m.proposals_reject_named({ name: proposal.name })}
		onclick={() => askReject(proposal)}
	>
		{m.proposals_reject()}
	</Button>
{/snippet}

{#snippet documents(proposal: Proposal)}
	{@const first = proposal.documents[0]}
	<span class="flex min-w-0 flex-col items-start gap-0.5">
		{#if first}
			<BeamTitle
				title={first.title}
				class="max-w-full text-sm"
				onview={() =>
					openBeam(
						proposal.documents.map((each) => each.document_id),
						first.document_id,
						proposal.name
					)}
			/>
		{/if}
		{#if more(proposal)}
			<span class="text-xs text-muted-foreground">{more(proposal)}</span>
		{/if}
	</span>
{/snippet}

<div class="flex flex-col gap-3">
	{#if kinds.length > 1}
		<!-- What the tab holds behind the info button beside the kinds (web/DESIGN.md, "Master
		     data tabs"). -->
		<div class="flex max-w-full min-w-0 items-center gap-1.5">
			<Segmented
				label={m.proposals_kinds_label()}
				class="min-w-0"
				value={kind}
				onchange={(value) => (kind = value as '' | ProposalKind)}
				options={[
					{
						value: '',
						label: m.proposals_all(),
						count: formatNumber((proposals ?? []).length)
					},
					...kinds.map((value) => ({
						value,
						label: phone.current ? SEGMENT_SHORT[value]() : SEGMENT[value](),
						count: formatNumber(counts[value])
					}))
				]}
			/>
			<InfoHint text={m.proposals_info()} about={m.master_proposals()} />
		</div>
	{/if}

	<PanelState
		{problem}
		loading={proposals === null}
		empty={found.length > 0
			? null
			: (proposals ?? []).length === 0
				? m.proposals_none()
				: m.proposals_none_found()}
		onretry={load}
	>
		{#if phone.current}
			<Card.Root size="flush" class="overflow-hidden">
				<ul class="divide-y" aria-label={m.master_proposals()}>
					{#each found as proposal (proposal.id)}
						<li class="flex flex-col gap-2 px-4 py-3" data-row>
							<span class="flex min-w-0 flex-col gap-0.5">
								<span class="font-medium break-words">{proposal.name}</span>
								{#if proposal.exists}
									<span class="text-meta text-muted-foreground">
										{m.proposals_exists({ name: proposal.exists.name })}
									</span>
								{/if}
								<span class="text-meta text-muted-foreground">
									{kindLabel(proposal.kind)} · {proposers(proposal, users)} · {count(proposal)}
								</span>
							</span>
							<span class="flex gap-2">{@render actions(proposal, true)}</span>
						</li>
					{/each}
				</ul>
			</Card.Root>
		{:else}
			<Card.Root size="flush" class="overflow-hidden">
				<Table.Root
					class="table-fixed"
					label={m.master_proposals()}
					aria-label={m.master_proposals()}
				>
					<Table.Header>
						<Table.Row>
							<Table.Head class="w-[22%] pl-4">{m.proposals_name()}</Table.Head>
							<Table.Head class="w-[13%]">{m.proposals_kind()}</Table.Head>
							<Table.Head class="w-[22%]">{m.proposals_proposed()}</Table.Head>
							<Table.Head>{m.proposals_documents()}</Table.Head>
							<Table.Head class="w-60 pr-4">
								<span class="sr-only">{m.proposals_actions()}</span>
							</Table.Head>
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each found as proposal (proposal.id)}
							<Table.Row class="h-14" data-row>
								<Table.Cell class="pl-4">
									<span class="block truncate font-medium">{proposal.name}</span>
									{#if proposal.exists}
										<span class="block truncate text-xs text-muted-foreground">
											{m.proposals_exists({ name: proposal.exists.name })}
										</span>
									{/if}
								</Table.Cell>
								<Table.Cell>{kindLabel(proposal.kind)}</Table.Cell>
								<Table.Cell>
									<span class="flex min-w-0 flex-col">
										<span class="truncate text-sm">{proposers(proposal, users)}</span>
										<span class="text-xs text-muted-foreground">{when(proposal)}</span>
									</span>
								</Table.Cell>
								<Table.Cell>{@render documents(proposal)}</Table.Cell>
								<Table.Cell class="pr-4">
									<span class="flex justify-end gap-2">{@render actions(proposal, false)}</span>
								</Table.Cell>
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			</Card.Root>
		{/if}
	</PanelState>

	{#if found.length > 0}
		<p class="text-sm text-muted-foreground">{m.proposals_hint()}</p>
	{/if}
</div>

{#if rejecting}
	<RejectProposalDialog bind:open={asking} proposal={rejecting} {users} onrejected={rejected} />
{/if}
