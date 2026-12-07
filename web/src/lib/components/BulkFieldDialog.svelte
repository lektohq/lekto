<script lang="ts">
	import FieldTypeTile from '#lib/components/FieldTypeTile.svelte';
	import FieldValueInput from '#lib/components/FieldValueInput.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import type { BulkAction } from '#lib/bulk.svelte.ts';
	import { emptyValue, fieldTypeLabel, toApi, type InputValue } from '#lib/fields.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// "Feld setzen" of the selection mode (web/DESIGN.md, "Choosing many"): a field, then its
	// value in the input of the document's form (`FieldValueInput`); left empty, it removes the
	// value. Where the page knows the types of the chosen documents (`types`; null: every hit),
	// each field says for how many it fits, those for all first, and a warning names how many
	// are skipped; the button says for how many it sets.
	let {
		open = $bindable(false),
		fields,
		types,
		documents,
		start
	}: {
		open?: boolean;
		fields: readonly FieldDefinition[];
		/** The document types of the chosen documents (null: no type); null: not known. */
		types: readonly (string | null)[] | null;
		/** The chosen documents in words: "3 Dokumente". */
		documents: string;
		start: (action: BulkAction) => Promise<void>;
	} = $props();

	let fieldId = $state('');
	let value = $state<InputValue>('');

	const field = $derived(fields.find((entry) => entry.id === fieldId) ?? null);
	/** For how many of the chosen documents `definition` fits; null: not known. */
	function fitting(definition: FieldDefinition): number | null {
		if (types === null) return null;
		const only = definition.document_type_ids;
		if (only === null || only === undefined) return types.length;
		return types.filter((type) => type !== null && only.includes(type)).length;
	}
	const options = $derived(
		fields
			.map((definition) => ({ definition, fit: fitting(definition) }))
			.filter(({ fit }) => fit !== 0)
			.sort(
				(a, b) => (b.fit ?? 0) - (a.fit ?? 0) || a.definition.name.localeCompare(b.definition.name)
			)
			.map(({ definition, fit }) => ({
				value: definition.id,
				label: definition.name,
				hint:
					fit === null || types === null || fit === types.length
						? fieldTypeLabel(definition.data_type)
						: m.bulk_field_fits({
								type: fieldTypeLabel(definition.data_type),
								fit: formatNumber(fit),
								total: formatNumber(types.length)
							})
			}))
	);
	const fit = $derived(field ? fitting(field) : null);
	const skipped = $derived(types !== null && fit !== null ? types.length - fit : 0);
	const apiValue = $derived(field ? toApi(field.data_type, value) : null);
	const submitLabel = $derived(
		apiValue === null
			? m.bulk_field_remove()
			: skipped > 0 && fit !== null
				? m.bulk_field_set_some({ fit: formatNumber(fit) })
				: m.bulk_set()
	);

	function pick(id: string) {
		fieldId = id;
		const chosen = fields.find((entry) => entry.id === id);
		value = chosen ? emptyValue(chosen.data_type) : '';
	}

	$effect(() => {
		if (!open) pick('');
	});
</script>

<FormDialog
	bind:open
	title={m.bulk_field_title()}
	description={m.bulk_hint({ documents })}
	{submitLabel}
	disabled={field === null}
	action={() => start({ kind: 'set_field', field_id: fieldId, value: apiValue })}
>
	<Field.Field>
		<Field.Label for="bulk-field">{m.bulk_field()}</Field.Label>
		<SearchSelect
			id="bulk-field"
			title={m.bulk_field_pick()}
			value={fieldId}
			onchange={pick}
			{options}
			placeholder={m.bulk_field_pick()}
		>
			{#snippet chosen(option)}
				{@const definition = fields.find((entry) => entry.id === option.value)}
				<span class="flex min-w-0 items-center gap-2">
					{#if definition}<FieldTypeTile type={definition.data_type} class="size-6" />{/if}
					<span class="truncate">{option.label}</span>
				</span>
			{/snippet}
		</SearchSelect>
	</Field.Field>
	{#if field}
		{#if skipped > 0}
			<Alert.Root variant="warning">
				<Alert.Description>
					{skipped === 1
						? m.bulk_field_skips_one({ total: formatNumber(types?.length ?? 0) })
						: m.bulk_field_skips({
								count: formatNumber(skipped),
								total: formatNumber(types?.length ?? 0)
							})}
				</Alert.Description>
			</Alert.Root>
		{/if}
		<Field.Field>
			<Field.Label for="bulk-field-value">{m.bulk_field_value()}</Field.Label>
			<FieldValueInput {field} bind:value id="bulk-field-value" />
			<Field.Description>{m.bulk_field_empty()}</Field.Description>
		</Field.Field>
	{/if}
</FormDialog>
