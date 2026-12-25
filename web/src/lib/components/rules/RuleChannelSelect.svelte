<script lang="ts">
	import HintLabel from '#lib/components/HintLabel.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';

	// The channel a rule of the intake belongs to: a mail rule's mailbox, a folder rule's folder.
	// Chosen for a new rule; a stored one keeps it (`stored`), so the field is off, and the hint
	// says so before the first save already, as a field's data type does.
	let {
		id,
		label,
		hint,
		value = $bindable(),
		channels,
		stored,
		error
	}: {
		id: string;
		label: string;
		hint: string;
		/** The id of the channel; empty for none yet. */
		value: string;
		channels: readonly { id: string; name: string }[];
		stored: boolean;
		error?: string;
	} = $props();
</script>

<Field.Field>
	<HintLabel for={id} {label} {hint} />
	<Select
		{id}
		bind:value
		disabled={stored}
		options={channels.map((channel) => ({ value: channel.id, label: channel.name }))}
		aria-invalid={error ? true : undefined}
		aria-describedby={error ? `${id}-error` : undefined}
	/>
	{#if error}<Field.Error id="{id}-error">{error}</Field.Error>{/if}
</Field.Field>
