<script lang="ts">
	import { untrack } from 'svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { formatList, formatNumber } from '#lib/i18n.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { MAX_PROPOSAL_NOTE, reject, type Proposal } from '#lib/proposals.ts';

	// "„…“ verwerfen" (docs/use/master-data.md, "Proposals"): a note for who proposed the name,
	// who see it at their documents; it may stay empty. A name that exists already starts it
	// with what it is. The proposal rejected goes to `onrejected`.
	let {
		open = $bindable(false),
		proposal,
		users,
		onrejected
	}: {
		open?: boolean;
		proposal: Proposal;
		users: readonly UserName[];
		onrejected: (proposal: Proposal) => void;
	} = $props();

	const uid = $props.id();
	let note = $state('');

	$effect(() => {
		if (!open) return;
		untrack(
			() => (note = proposal.exists ? m.proposal_note_exists({ name: proposal.exists.name }) : '')
		);
	});

	const people = $derived(proposal.proposed_by.map((id) => userName(users, id)));
	const description = $derived(
		people.length === 1
			? m.proposal_reject_description_one({ person: people[0] })
			: m.proposal_reject_description({ people: formatList(people) })
	);

	async function submit() {
		onrejected(await reject(proposal.id, note));
	}
</script>

<FormDialog
	bind:open
	title={m.proposal_reject_title({ name: proposal.name })}
	{description}
	submitLabel={m.proposals_reject()}
	size="sm"
	destructive
	action={submit}
>
	<Field.Field>
		<Field.Label for="{uid}-note">{m.proposal_note()}</Field.Label>
		<Textarea id="{uid}-note" bind:value={note} maxlength={MAX_PROPOSAL_NOTE} rows={3} />
		<p class="self-end text-meta text-muted-foreground tabular-nums">
			{formatNumber(note.length)} / {formatNumber(MAX_PROPOSAL_NOTE)}
		</p>
	</Field.Field>
</FormDialog>
