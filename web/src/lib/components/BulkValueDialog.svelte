<script lang="ts">
	import type { Snippet } from 'svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// One value set on many documents (contact, type, topic, space; web/DESIGN.md, "Choosing
	// many"): the dialog holds what is chosen until it is set and is empty when it opens again.
	// `field` draws the input, which `label` names by its id (`id`, or `labelledby` where the
	// input is no form control).
	let {
		open = $bindable(false),
		id,
		title,
		label,
		documents,
		submitLabel = m.bulk_set(),
		required = false,
		group = false,
		action,
		field
	}: {
		open?: boolean;
		id: string;
		title: string;
		label: string;
		/** The chosen documents in words: "3 Dokumente". */
		documents: string;
		submitLabel?: string;
		/** Nothing chosen sets nothing; else it takes the value away. */
		required?: boolean;
		/** The input is no form control: the label names it by `{id}-label`. */
		group?: boolean;
		/** Set the value (null: none). */
		action: (value: string | null) => Promise<void>;
		field: Snippet<[value: string, choose: (value: string) => void]>;
	} = $props();

	let value = $state('');
	$effect(() => {
		if (!open) value = '';
	});
</script>

<FormDialog
	bind:open
	{title}
	description={m.bulk_hint({ documents })}
	{submitLabel}
	disabled={required && value === ''}
	action={() => action(value || null)}
>
	<Field.Field>
		<Field.Label {...group ? { id: `${id}-label` } : { for: id }}>{label}</Field.Label>
		{@render field(value, (next) => (value = next))}
	</Field.Field>
</FormDialog>
