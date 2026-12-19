<script lang="ts">
	import { untrack } from 'svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { MASTER_LIMITS } from '#lib/masterdata-api.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { propose, type Proposal, type ProposalKind } from '#lib/proposals.ts';

	// "Kontakt vorschlagen": who edits the document but may not create the kind proposes the name
	// (filled in, and to be changed) to who may (docs/use/master-data.md, "Proposals"). The
	// proposal it makes goes to `onproposed`; a name of the kind that exists the API refuses,
	// and the dialog stays open with its reason.
	let {
		open = $bindable(false),
		kind,
		name: initial,
		document,
		onproposed
	}: {
		open?: boolean;
		kind: ProposalKind;
		/** The name it starts with. */
		name: string;
		/** The document it is proposed for. */
		document: string;
		onproposed: (proposal: Proposal) => void;
	} = $props();

	const uid = $props.id();
	let name = $state('');

	$effect(() => {
		if (!open) return;
		untrack(() => (name = initial.trim()));
	});

	const TITLE: Record<ProposalKind, () => string> = {
		contact: m.propose_title_contact,
		document_type: m.propose_title_document_type,
		tag: m.propose_title_tag
	};
	const DESCRIPTION: Record<ProposalKind, () => string> = {
		contact: m.propose_description_contact,
		document_type: m.propose_description_document_type,
		tag: m.propose_description_tag
	};

	async function submit() {
		onproposed(await propose(kind, name, document));
	}
</script>

<FormDialog
	bind:open
	title={TITLE[kind]()}
	description={DESCRIPTION[kind]()}
	submitLabel={m.propose_submit()}
	size="sm"
	disabled={name.trim() === ''}
	action={submit}
>
	{#snippet children(error, errorId)}
		<Field.Field>
			<Field.Label for="{uid}-name">{m.field_name()}</Field.Label>
			<Input
				id="{uid}-name"
				bind:value={name}
				maxlength={MASTER_LIMITS.name}
				required
				aria-invalid={error ? true : undefined}
				aria-describedby={error ? errorId : undefined}
			/>
		</Field.Field>
	{/snippet}
</FormDialog>
