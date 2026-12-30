<script lang="ts" module>
	import type { Filters } from '#lib/filters.ts';

	/** How many of the chosen documents have a document type (null: none). */
	export interface TypeCount {
		type: string | null;
		count: number;
	}

	/** The types of chosen documents, counted. */
	export function countTypes(types: readonly (string | null)[]): TypeCount[] {
		const counts: TypeCount[] = [];
		for (const type of types) {
			const known = counts.find((entry) => entry.type === type);
			if (known) known.count += 1;
			else counts.push({ type, count: 1 });
		}
		return counts;
	}

	/** The types of every hit, from the facets of the hits' filter: they count each type
	 * without what the filter chooses of the types, so one it does not take has no hits. */
	export function hitTypes(
		facets: readonly { id: string | null; count: number }[],
		{ types, notTypes, without }: Pick<Filters, 'types' | 'notTypes' | 'without'>
	): TypeCount[] {
		const none = without.includes('document_type');
		const any = types.length === 0 && !none;
		const taken = (id: string | null) =>
			id === null ? any || none : (any || types.includes(id)) && !notTypes.includes(id);
		return facets
			.filter((facet) => taken(facet.id))
			.map((facet) => ({ type: facet.id, count: facet.count }));
	}
</script>

<script lang="ts">
	import FieldTypeTile from '#lib/components/FieldTypeTile.svelte';
	import FieldValueInput from '#lib/components/FieldValueInput.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import type { BulkAction } from '#lib/bulk.svelte.ts';
	import { emptyValue, fieldTypeLabel, toApi, type InputValue } from '#lib/fields.ts';
	import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// "Feld setzen" of the selection mode (web/DESIGN.md, "Choosing many"): a field, then its
	// value in the input of the document's form (`FieldValueInput`); left empty, it removes the
	// value. Where the page knows the types of the chosen documents (`types`, of every hit from the
	// facets; null: words search),
	// each field says for how many it fits, those for all first, and a warning names how many
	// are skipped; the button says for how many it sets. A template field is not offered: Lekto
	// computes it (a line names those left out).
	let {
		open = $bindable(false),
		fields,
		types,
		documents,
		start
	}: {
		open?: boolean;
		fields: readonly FieldDefinition[];
		/** The document types of the chosen documents, counted; null: not known. */
		types: readonly TypeCount[] | null;
		/** The chosen documents in words: "3 Dokumente". */
		documents: string;
		start: (action: BulkAction) => Promise<void>;
	} = $props();

	let fieldId = $state('');
	let value = $state<InputValue>('');
	/** What the value's input shows cannot be read (`FieldValueInput`): sent, it would remove the
	 * value of all of them. */
	let unreadable = $state(false);

	const field = $derived(fields.find((entry) => entry.id === fieldId) ?? null);
	const total = $derived(types?.reduce((sum, entry) => sum + entry.count, 0) ?? 0);
	/** For how many of the chosen documents `definition` fits; null: not known. */
	function fitting(definition: FieldDefinition): number | null {
		if (types === null) return null;
		const only = definition.document_type_ids;
		if (only === null || only === undefined) return total;
		return types
			.filter((entry) => entry.type !== null && only.includes(entry.type))
			.reduce((sum, entry) => sum + entry.count, 0);
	}
	const fits = $derived(
		fields
			.map((definition) => ({ definition, fit: fitting(definition) }))
			.filter(({ fit }) => fit !== 0)
	);
	const computed = $derived(
		fits
			.filter(({ definition }) => definition.assignment === 'template')
			.map(({ definition }) => quoted(definition.name))
	);
	const options = $derived(
		fits
			.filter(({ definition }) => definition.assignment !== 'template')
			.sort((a, b) => (b.fit ?? 0) - (a.fit ?? 0))
			.map(({ definition, fit }) => ({
				value: definition.id,
				label: definition.name,
				hint:
					fit === null || fit === total
						? fieldTypeLabel(definition.data_type)
						: m.bulk_field_fits({
								type: fieldTypeLabel(definition.data_type),
								fit: formatNumber(fit),
								total: formatNumber(total)
							})
			}))
	);
	const fit = $derived(field ? fitting(field) : null);
	const skipped = $derived(fit !== null ? total - fit : 0);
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
	disabled={field === null || unreadable}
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
				{const definition = $derived(fields.find((entry) => entry.id === option.value))}
				<span class="flex min-w-0 items-center gap-2">
					{#if definition}<FieldTypeTile type={definition.data_type} class="size-6" />{/if}
					<span class="truncate">{option.label}</span>
				</span>
			{/snippet}
		</SearchSelect>
		{#if computed.length > 0}
			<Field.Description>{m.computed_left_out({ names: formatList(computed) })}</Field.Description>
		{/if}
	</Field.Field>
	{#if field}
		{#if skipped > 0}
			<Alert.Root variant="warning">
				<Alert.Description>
					{skipped === 1
						? m.bulk_field_skips_one({ total: formatNumber(total) })
						: m.bulk_field_skips({
								count: formatNumber(skipped),
								total: formatNumber(total)
							})}
				</Alert.Description>
			</Alert.Root>
		{/if}
		<Field.Field>
			<Field.Label for="bulk-field-value">{m.bulk_field_value()}</Field.Label>
			<!-- Anew for each field: a date typed in part is nothing of the next. -->
			{#key field.id}
				<FieldValueInput
					{field}
					bind:value
					id="bulk-field-value"
					onunreadable={(is) => (unreadable = is)}
				/>
			{/key}
			<Field.Description>{m.bulk_field_empty()}</Field.Description>
		</Field.Field>
	{/if}
</FormDialog>
