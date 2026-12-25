<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { leftText } from '#lib/filing.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { unsaved } from '#lib/unsaved.svelte.ts';

	// "Verschieben" of one document: into another of `targets`, or handed over.
	let {
		document,
		targets,
		lookup,
		onmoved,
		onhandedover
	}: {
		document: Pick<components['schemas']['DocumentDetails'], 'id'>;
		targets: readonly { value: string; label: string }[];
		lookup: Lookup | null;
		onmoved: () => void;
		/** It left the caller's hands. */
		onhandedover: () => unknown;
	} = $props();

	const uid = $props.id();
	let open = $state(false);
	let target = $state('');

	export function start() {
		target = targets[0]?.value ?? '';
		open = true;
	}

	const send = () =>
		unwrap(
			api.POST('/api/v1/documents/{id}/move', {
				params: { path: { id: document.id } },
				body: { space_id: target }
			})
		);

	const here = stillHere(() => document.id);

	async function move() {
		if (!target) return;
		const still = here();
		const into = lookup?.spaces.find((space) => space.id === target);
		// Handed over (a personal space the caller is no member of is not among their spaces),
		// or into a space the caller only reads: the document leaves their hands, and the view
		// goes back where it came from instead of showing it gone. What they typed in its form and
		// did not save asks before; who stays is back in the form.
		if (!into || into.role !== 'edit') {
			await unsaved.before(async () => {
				await send();
				toast.success(leftText(target, lookup, { id: session.user?.id }));
				open = false;
				if (still()) await onhandedover();
			});
			return;
		}
		await send();
		toast.success(m.move_done());
		onmoved();
	}
</script>

<FormDialog
	bind:open
	title={m.move_title()}
	description={m.move_hint()}
	submitLabel={m.move_title()}
	disabled={!target}
	action={move}
>
	<Field.Field>
		<Field.Label for="{uid}-space">{m.field_space()}</Field.Label>
		<Select id="{uid}-space" bind:value={target} options={targets} />
	</Field.Field>
</FormDialog>
