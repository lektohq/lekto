<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-master-data.md`.
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { cn } from '#lib/utils.ts';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import { MASTER_LIMITS } from '#lib/masterdata-api.ts';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import AssignmentList from '#lib/components/AssignmentList.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import FieldValuesTab from '#lib/components/FieldValuesTab.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import Select from '#lib/components/Select.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { FIELD_TYPES, fieldTypeLabel } from '#lib/fields.ts';
	import type { FieldDefinition, MasterData } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	type DataType = components['schemas']['FieldType'];

	// Add a field definition (`initial` null) or change one: name, description, position, choices,
	// the types it applies to and is required for; delete one. The data type is fixed once it
	// exists; the key templates use is shown.
	let {
		open = $bindable(false),
		initial = null,
		types,
		onsaved
	}: {
		open?: boolean;
		initial?: FieldDefinition | null;
		types: readonly MasterData[];
		onsaved: () => void;
	} = $props();

	let name = $state('');
	let dataType = $state<DataType>('text');
	let global = $state(true);
	let scope = $state<string[]>([]);
	// Required everywhere (global) or for these of its types.
	let required = $state(false);
	let requiredTypes = $state<string[]>([]);
	let choices = $state('');
	// What belongs in the field, for the language model.
	let description = $state('');
	// Set by hand only: the language model is never asked for it.
	let manual = $state(false);
	// Where it stands among the fields: smaller first, the same by name (empty: 0).
	let position = $state<number | null>(0);
	// The types it applies to stand in a tab of their own; what became of its values read, in
	// another, where there are any (`FieldValuesTab`).
	let tab = $state('general');
	let values = $state<components['schemas']['FieldValuesOut'] | null>(null);
	const counted = $derived(
		values ? Object.values(values.counts).reduce((sum, count) => sum + count, 0) : 0
	);
	const tabs = $derived([
		{ value: 'general', label: m.master_tab_general() },
		{
			value: 'types',
			label: m.master_types(),
			count: global ? m.field_def_scope_all_short() : scope.length
		},
		...(counted > 0 ? [{ value: 'values', label: m.master_tab_values(), count: counted }] : [])
	]);

	async function loadValues(id: string) {
		try {
			const found = await unwrap(
				api.GET('/api/v1/fields/{id}/values', { params: { path: { id } } })
			);
			if (open && initial?.id === id) values = found;
		} catch {
			// The editor stands without the tab.
		}
	}

	$effect(() => {
		if (!open) return;
		tab = 'general';
		name = initial?.name ?? '';
		dataType = initial?.data_type ?? 'text';
		global = initial ? initial.document_type_ids === null : true;
		scope = initial?.document_type_ids ? [...initial.document_type_ids] : [];
		required = initial?.required ?? false;
		requiredTypes = initial ? [...initial.required_document_type_ids] : [];
		choices = initial ? initial.choices.join('\n') : '';
		description = initial?.description ?? '';
		manual = initial?.assignment === 'manual';
		position = initial?.position ?? 0;
		values = null;
		if (initial) void loadValues(initial.id);
	});

	const isChoice = $derived((initial?.data_type ?? dataType) === 'choice');

	async function save() {
		const list = choices
			.split('\n')
			.map((line) => line.trim())
			.filter(Boolean);
		const document_type_ids = global ? null : scope;
		const assignment = manual ? ('manual' as const) : ('auto' as const);
		const requirement = {
			required: global && required,
			required_document_type_ids: global ? [] : requiredTypes.filter((id) => scope.includes(id))
		};
		if (initial === null) {
			await unwrap(
				api.POST('/api/v1/fields', {
					body: {
						name: name.trim(),
						data_type: dataType,
						description: description.trim() || null,
						assignment,
						position: position ?? 0,
						document_type_ids,
						...requirement,
						...(dataType === 'choice' ? { choices: list } : {})
					}
				})
			);
		} else {
			await unwrap(
				api.PATCH('/api/v1/fields/{id}', {
					params: { path: { id: initial.id } },
					body: {
						name: name.trim(),
						description: description.trim() || null,
						assignment,
						position: position ?? 0,
						document_type_ids,
						...requirement,
						...(initial.data_type === 'choice' ? { choices: list } : {})
					}
				})
			);
		}
		toast.success(m.master_saved());
		onsaved();
	}

	async function remove() {
		if (!initial) return;
		await unwrap(api.DELETE('/api/v1/fields/{id}', { params: { path: { id: initial.id } } }));
		toast.success(m.master_deleted());
		open = false;
		onsaved();
	}
</script>

<EditorShell
	bind:open
	title={initial === null ? m.master_add_field() : m.field_def_edit()}
	shortTitle={initial === null ? m.master_add_field() : m.master_field()}
	submitLabel={m.save()}
	disabled={name.trim() === ''}
	action={save}
	ondelete={initial ? remove : undefined}
	deleteTitle={m.master_delete({ name: initial?.name ?? '' })}
	deleteDescription={m.master_delete_confirm()}
	{tabs}
	bind:tab
	fixed
>
	{#if tab === 'general'}
		<Field.Field>
			<Field.Label for="field-def-name">{m.field_name()}</Field.Label>
			<Input id="field-def-name" bind:value={name} maxlength={MASTER_LIMITS.name} required />
			{#if initial}
				<!-- The key templates use, from the saved name (a new name renames it in templates). -->
				<div class="flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">
					<span id="field-def-key-label">{m.field_def_key()}:</span>
					<code
						class="rounded-md bg-secondary px-1.5 py-0.5 font-mono text-meta break-all text-foreground"
						aria-labelledby="field-def-key-label"
					>
						{`field.${initial.key}`}
					</code>
					<InfoHint text={m.field_def_key_hint()} about={m.field_def_key()} />
				</div>
			{/if}
		</Field.Field>
		<Field.Field>
			<HintLabel for="field-def-type" label={m.field_def_type()} hint={m.field_def_hint()} />
			<Select
				id="field-def-type"
				bind:value={dataType as string}
				disabled={initial !== null}
				options={FIELD_TYPES.map((type) => ({ value: type, label: fieldTypeLabel(type) }))}
			/>
		</Field.Field>
		<Field.Field>
			<HintLabel
				for="field-def-description"
				label={m.field_def_description()}
				hint={m.field_def_description_hint()}
				hintId="field-def-description-hint"
			/>
			<Textarea
				id="field-def-description"
				bind:value={description}
				rows={3}
				maxlength={MASTER_LIMITS.description}
				aria-describedby="field-def-description-hint"
			/>
		</Field.Field>
		<Field.Field>
			<HintLabel
				for="field-def-position"
				label={m.field_def_position()}
				hint={m.field_def_position_hint()}
			/>
			<Input
				id="field-def-position"
				type="number"
				min={MASTER_LIMITS.position.min}
				max={MASTER_LIMITS.position.max}
				step={1}
				bind:value={position}
				class="w-32"
			/>
			<Field.Description>{m.field_def_position_rule()}</Field.Description>
		</Field.Field>
		<SwitchRow
			bind:checked={manual}
			label={m.field_def_manual()}
			line={m.field_def_manual_line()}
			hint={m.field_def_manual_hint()}
		/>
		{#if isChoice}
			<Field.Field>
				<HintLabel
					for="field-def-choices"
					label={m.field_def_choices()}
					hint={m.field_def_choices_hint()}
				/>
				<Textarea id="field-def-choices" bind:value={choices} rows={4} />
			</Field.Field>
		{/if}
	{:else if tab === 'types'}
		<fieldset class="flex flex-col gap-2" aria-labelledby="field-def-scope-label">
			<div class="mb-1 flex items-center gap-1">
				<span id="field-def-scope-label" class="text-sm font-medium">{m.field_def_scope()}</span>
				<InfoHint text={m.field_def_required_hint()} about={m.field_def_scope()} />
			</div>
			<!-- Every type or certain ones, as the kind of a new tag is chosen (`ChoiceCard`). -->
			<div class="grid gap-2 sm:grid-cols-2">
				{#each [true, false] as every (every)}
					<ChoiceCard
						name="field-def-scope"
						checked={global === every}
						onchange={() => (global = every)}
					>
						<span class="text-sm font-medium">
							{every ? m.field_def_scope_global() : m.field_def_scope_some()}
						</span>
					</ChoiceCard>
				{/each}
			</div>
			{#if global}
				<div
					class={cn(cardVariants({ size: 'sm' }), 'mt-1 flex items-center justify-between gap-3')}
				>
					<span id="field-def-required-label" class="text-sm">
						{m.field_def_required_everywhere()}
					</span>
					<Switch bind:checked={required} aria-labelledby="field-def-required-label" />
				</div>
			{:else}
				<AssignmentList
					assigned={scope.map((id) => ({ id, required: requiredTypes.includes(id) }))}
					candidates={types}
					label={m.field_def_scope()}
					addLabel={m.field_def_add_type()}
					emptyLabel={m.field_def_no_type()}
					onchange={(items) => {
						scope = items.map((item) => item.id);
						requiredTypes = items.filter((item) => item.required).map((item) => item.id);
					}}
				/>
			{/if}
		</fieldset>
	{:else if tab === 'values' && values && initial}
		<FieldValuesTab field={initial} {values} />
	{/if}
</EditorShell>
