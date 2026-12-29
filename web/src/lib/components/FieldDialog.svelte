<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-master-data.md`.
	import { untrack } from 'svelte';
	import Braces from '@lucide/svelte/icons/braces';
	import Pencil from '@lucide/svelte/icons/pencil';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import ScanText from '@lucide/svelte/icons/scan-text';
	import { goto } from '$app/navigation';
	import { systemHref } from '#lib/addresses.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { cn } from '#lib/utils.ts';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import { MASTER_LIMITS } from '#lib/masterdata-api.ts';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import AssignmentList from '#lib/components/AssignmentList.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import PresetExportButton from '#lib/components/presets/PresetExportButton.svelte';
	import ComputedValuesTab from '#lib/components/ComputedValuesTab.svelte';
	import FieldValuesTab from '#lib/components/FieldValuesTab.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import Select from '#lib/components/Select.svelte';
	import TemplateInput from '#lib/components/templates/TemplateInput.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { ASSIGNMENT_LABELS, FIELD_TYPES, fieldTypeLabel } from '#lib/fields.ts';
	import type { DocumentType, FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { FieldBody } from '#lib/preset-drafts.ts';
	import { readOnlyNote } from '#lib/roles.ts';
	import { session } from '#lib/session.svelte.ts';

	type DataType = components['schemas']['FieldType'];
	type Assignment = components['schemas']['Assignment'];
	type Switched = components['schemas']['FieldSwitchOut'];
	type Valued = components['schemas']['FieldDocumentCountOut'];

	/** Where a field's value comes from, as the choice offers it. */
	const ORIGINS = [
		{ value: 'auto', icon: ScanText, line: m.field_def_auto_line },
		{ value: 'manual', icon: Pencil, line: m.field_def_manual_line },
		{ value: 'template', icon: Braces, line: m.field_def_template_line }
	] as const;

	// Add a field definition (`initial` null) or change one: name, description, position, choices,
	// the types it applies to and is required for; delete one. The data type is fixed once it
	// exists; the key templates use is shown. Its value is read by the model, set by hand or
	// computed from a template (`assignment`): a template field has its template with an example,
	// "Alle neu berechnen", and saving a template asks first with what it would do to the values.
	// A field an import makes (`draft`) is edited here before it is made: filled in from its
	// preset, its name fixed, and what is chosen goes back to the import (`ontake`), not saved.
	// Who may not maintain the fields sees one without changing it (`readonly`): its fields off,
	// nothing saves, computes anew, deletes or exports, and a note says who may. Who may only
	// create fields makes one without a template (`origins`).
	let {
		open = $bindable(false),
		initial = null,
		types,
		onsaved,
		ondeleted,
		draft = null,
		readonly = false
	}: {
		open?: boolean;
		initial?: FieldDefinition | null;
		types: readonly DocumentType[];
		onsaved: () => void;
		/** `initial` is deleted, and the dialog closed. */
		ondeleted?: (id: string) => void;
		/** A field an import makes, and what takes the settings chosen (`initial` is null). */
		draft?: { field: FieldDefinition; ontake: (body: FieldBody) => void } | null;
		/** Only shown: the person may not maintain the fields. */
		readonly?: boolean;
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
	// Read by the model, set by hand only, or computed from `template`.
	let assignment = $state<Assignment>('auto');
	// A template field is part of maintaining the fields.
	const origins = $derived(
		readonly || session.may('manage:fields')
			? ORIGINS
			: ORIGINS.filter((origin) => origin.value !== 'template')
	);
	let template = $state('');
	// A saved template field's, null while not known: the documents with a value, whoever may read
	// them, for who may delete the field; and those it applies to, of every user, for an admin.
	let valued = $state<Valued | null>(null);
	let applies = $state<number | null>(null);
	// Those with a value beside those of its types, which leave the trash out.
	const inUse = $derived(valued && valued.total - valued.trashed);
	// Saving a template asks first: how many documents have a value it replaces, whoever may read
	// them (`replaced`), and what becomes of those the person may read (`switched`).
	let replaced = $state<Valued>({ total: 0, trashed: 0 });
	let switched = $state<Switched | null>(null);
	let asking = $state(false);
	let recomputing = $state(false);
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
		// A template field's: what Lekto computed, from the start.
		...(initial?.assignment === 'template'
			? [{ value: 'values', label: m.master_tab_values(), count: inUse ?? undefined }]
			: counted > 0
				? [{ value: 'values', label: m.master_tab_values(), count: counted }]
				: [])
	]);

	const countValued = (id: string): Promise<Valued> =>
		unwrap(api.GET('/api/v1/fields/{id}/documents/count', { params: { path: { id } } }));

	/** `one` or `many` of the documents with a value, and how many of them lie in the trash,
	 * where no list shows them. */
	function told(
		{ total, trashed }: Valued,
		one: () => string,
		many: (inputs: { count: string }) => string
	): string {
		const text = total === 1 ? one() : many({ count: formatNumber(total) });
		if (trashed === 0) return text;
		return `${text} ${m.field_valued_trash({ count: formatNumber(trashed) })}`;
	}

	async function loadValued({ id }: FieldDefinition) {
		try {
			const found = await countValued(id);
			if (open && initial?.id === id) valued = found;
		} catch {
			// The questions say that the number is not known.
		}
	}

	async function loadApplies({ id, document_type_ids }: FieldDefinition) {
		try {
			const { total } = await unwrap(
				api.GET('/api/v1/documents/count', {
					params: {
						query: { document_type_id: document_type_ids ?? undefined, all_users: true }
					}
				})
			);
			if (open && initial?.id === id) applies = total;
		} catch {
			// The editor stands without the figure.
		}
	}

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

	// The form starts from the field, or the draft of one, when the dialog opens or shows another
	// one, never again while it is open; what the person typed and chose stays.
	let filledFor: string | null = null;
	$effect(() => {
		const key = open ? (initial?.id ?? (draft ? `draft:${draft.field.name}` : 'new')) : null;
		if (key === filledFor) return;
		filledFor = key;
		if (key !== null) untrack(fill);
	});

	function fill() {
		const base = initial ?? draft?.field ?? null;
		tab = 'general';
		name = base?.name ?? '';
		dataType = base?.data_type ?? 'text';
		global = base ? base.document_type_ids === null : true;
		scope = base?.document_type_ids ? [...base.document_type_ids] : [];
		required = base?.required ?? false;
		requiredTypes = base ? [...base.required_document_type_ids] : [];
		choices = base ? base.choices.join('\n') : '';
		description = base?.description ?? '';
		assignment = base?.assignment ?? 'auto';
		template = base?.template ?? '';
		position = base?.position ?? 0;
		values = null;
		valued = null;
		applies = null;
		switched = null;
		if (initial) void loadValues(initial.id);
		if (initial?.assignment === 'template') {
			if (session.may('manage:fields')) void loadValued(initial);
			if (session.isAdmin) void loadApplies(initial);
		}
	}

	const isChoice = $derived((initial?.data_type ?? dataType) === 'choice');
	// The options as they are typed, one per line.
	const options = $derived(
		choices
			.split('\n')
			.map((line) => line.trim())
			.filter(Boolean)
	);
	// A saved one is gone or renamed: saving pauses the rules that name it.
	const optionGone = $derived(
		initial?.choices.some((choice) => !options.includes(choice)) ?? false
	);
	const wasTemplate = $derived(initial?.assignment === 'template');
	// A saved field switched to a template, or its template changed: saving asks first.
	const switching = $derived(
		initial !== null &&
			assignment === 'template' &&
			(!wasTemplate || template.trim() !== (initial.template ?? '').trim())
	);
	// On how many of the documents with a value the question counts, where not on all: on those the
	// person may read, and on the first ones of very many.
	const countedOn = $derived.by(() => {
		if (switched === null || switched.checked >= replaced.total) return null;
		const { checked, documents } = switched;
		const all = documents >= replaced.total;
		if (all || checked < documents) {
			return (all ? m.field_switch_checked : m.field_switch_read_first)({
				checked: formatNumber(checked),
				count: formatNumber(all ? replaced.total : documents)
			});
		}
		if (checked === 0) return m.field_switch_unread();
		return checked === 1
			? m.field_switch_read_one()
			: m.field_switch_read({ count: formatNumber(checked) });
	});
	// What the template computes and previews with: the field as it is typed (one not saved yet
	// has no id).
	const target = $derived<FieldDefinition>({
		...(initial ?? {
			id: '',
			name: name.trim(),
			key: '',
			required: false,
			required_document_type_ids: [],
			description: null,
			template: null,
			position: 0,
			created_at: '',
			document_count: null
		}),
		data_type: initial?.data_type ?? dataType,
		document_type_ids: global ? null : scope,
		choices: options,
		assignment: 'template'
	});
	const typeKeys = $derived(
		types.map((type) => ({
			id: type.id,
			key: type.key,
			name: type.name,
			relation_target: type.relation_target
		}))
	);

	async function save() {
		if (switching && initial) {
			const { id } = initial;
			const [all, found] = await Promise.all([
				countValued(id),
				unwrap(
					api.POST('/api/v1/fields/{id}/switch-preview', {
						params: { path: { id } },
						body: { template: template.trim() }
					})
				)
			]);
			if (all.total > 0) {
				// The editor stays (`stay`); the question saves and closes it.
				replaced = all;
				switched = found;
				asking = true;
				return;
			}
		}
		await store();
		if (switching) open = false;
	}

	async function store() {
		const document_type_ids = global ? null : scope;
		const computed = assignment === 'template' ? { template: template.trim() } : {};
		const requirement = {
			required: global && required,
			required_document_type_ids: global ? [] : requiredTypes.filter((id) => scope.includes(id))
		};
		if (draft) {
			draft.ontake({
				data_type: dataType,
				description: description.trim() || null,
				assignment,
				...computed,
				position: position ?? 0,
				document_type_ids,
				...requirement,
				...(dataType === 'choice' ? { choices: options } : {})
			});
			return;
		}
		if (initial === null) {
			await unwrap(
				api.POST('/api/v1/fields', {
					body: {
						name: name.trim(),
						data_type: dataType,
						description: description.trim() || null,
						assignment,
						...computed,
						position: position ?? 0,
						document_type_ids,
						...requirement,
						...(dataType === 'choice' ? { choices: options } : {})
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
						...computed,
						position: position ?? 0,
						document_type_ids,
						...requirement,
						...(initial.data_type === 'choice' ? { choices: options } : {})
					}
				})
			);
		}
		toast.success(initial ? m.master_saved() : m.master_created());
		onsaved();
	}

	async function recompute() {
		if (!initial) return;
		const name = initial.name;
		const { documents } = await unwrap(
			api.POST('/api/v1/fields/{id}/recompute', { params: { path: { id: initial.id } } })
		);
		const said =
			documents === 1
				? m.field_recompute_started_one({ name })
				: m.field_recompute_started({ name, count: formatNumber(documents) });
		toast.success(said, {
			action: { label: m.rule_apply_jobs(), onClick: () => void goto(systemHref('jobs')) }
		});
	}

	async function remove() {
		if (!initial) return;
		const { id } = initial;
		await unwrap(api.DELETE('/api/v1/fields/{id}', { params: { path: { id } } }));
		toast.success(m.master_deleted());
		open = false;
		ondeleted?.(id);
	}
</script>

<EditorShell
	bind:open
	title={initial === null
		? m.master_add_field()
		: readonly
			? initial.name
			: m.master_edit({ name: initial.name })}
	shortTitle={initial === null ? m.master_add_field() : m.master_field()}
	description={readonly ? readOnlyNote('fields') : draft ? m.preset_draft_hint() : undefined}
	submitLabel={draft ? m.preset_draft_take() : initial ? m.save() : m.create()}
	disabled={name.trim() === '' || (assignment === 'template' && template.trim() === '')}
	action={readonly ? undefined : save}
	stay={switching}
	ondelete={initial && !readonly ? remove : undefined}
	deleteTitle={m.master_delete({ name: initial?.name ?? '' })}
	deleteDescription={!wasTemplate
		? m.master_delete_confirm()
		: valued === null
			? m.field_delete_computed_some()
			: told(valued, m.field_delete_computed_one, m.field_delete_computed)}
	{tabs}
	bind:tab
	fixed
	headAction={initial && !readonly ? exportAction : undefined}
>
	<!-- Only shown, every field of the settings is off; the values stay a list to read. -->
	<fieldset class="contents" disabled={readonly}>
		{#if tab === 'general'}
			<Field.Field>
				<Field.Label for="field-def-name">{m.field_name()}</Field.Label>
				<Input
					id="field-def-name"
					bind:value={name}
					maxlength={MASTER_LIMITS.name}
					required
					readonly={draft !== null}
				/>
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
			<fieldset class="flex flex-col gap-2" aria-labelledby="field-def-assignment-label">
				<div class="flex items-center gap-1">
					<span id="field-def-assignment-label" class="text-sm font-medium">
						{m.field_def_assignment()}
					</span>
					<InfoHint text={m.field_def_assignment_hint()} about={m.field_def_assignment()} />
				</div>
				<!-- Where the value comes from, a choice among three (`ChoiceCard`). -->
				<div class={cn('grid gap-2', origins.length === 3 ? 'sm:grid-cols-3' : 'sm:grid-cols-2')}>
					{#each origins as origin (origin.value)}
						<ChoiceCard name="field-def-assignment" value={origin.value} bind:group={assignment}>
							<span class="flex items-center gap-1.5 text-sm font-medium">
								<origin.icon class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
								{ASSIGNMENT_LABELS[origin.value]()}
							</span>
							<span class="text-meta text-muted-foreground">{origin.line()}</span>
						</ChoiceCard>
					{/each}
				</div>
			</fieldset>
			{#if assignment === 'template'}
				<Field.Field>
					<HintLabel
						for="field-def-template"
						label={m.field_def_template_label()}
						hint={m.field_def_template_hint()}
					/>
					<TemplateInput
						id="field-def-template"
						bind:value={template}
						label={m.field_def_template_label()}
						maxlength={MASTER_LIMITS.template}
						purpose="field"
						{target}
						types={typeKeys}
						documentTypes={global ? null : scope}
						documentType={!global && scope.length === 1 ? scope[0] : null}
						example
						{readonly}
					/>
				</Field.Field>
				{#if initial && wasTemplate && !switching && !readonly}
					<!-- Saved and unchanged: an admin computes it anew on every document of its types. -->
					<div class="flex flex-wrap items-center gap-x-3 gap-y-1.5">
						<Button type="button" variant="outline" onclick={() => (recomputing = true)}>
							<RefreshCw aria-hidden="true" />
							{m.field_recompute()}
						</Button>
						{#if applies !== null}
							<span class="text-meta text-muted-foreground">
								{applies === 1
									? m.field_recompute_line_one()
									: m.field_recompute_line({ count: formatNumber(applies) })}
							</span>
						{/if}
					</div>
				{/if}
			{:else}
				<Field.Field>
					<!-- Read: what the model looks for. By hand: only a note below the field in the form. -->
					<HintLabel
						for="field-def-description"
						label={assignment === 'manual'
							? m.field_def_description_manual()
							: m.field_def_description()}
						hint={assignment === 'manual'
							? m.field_def_description_manual_hint()
							: m.field_def_description_hint()}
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
			{/if}
			{#if wasTemplate && assignment !== 'template'}
				<Alert.Root variant="note">
					<Alert.Description>
						{valued === null
							? m.field_left_template_some()
							: told(valued, m.field_left_template_one, m.field_left_template)}
					</Alert.Description>
				</Alert.Root>
			{/if}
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
			{#if isChoice}
				<Field.Field>
					<HintLabel
						for="field-def-choices"
						label={m.field_def_choices()}
						hint={m.field_def_choices_hint()}
					/>
					<Textarea id="field-def-choices" bind:value={choices} rows={4} />
				</Field.Field>
				{#if optionGone}
					<Alert.Root variant="note">
						<Alert.Description>{m.field_def_choices_removed()}</Alert.Description>
					</Alert.Root>
				{/if}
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
		{/if}
	</fieldset>
	{#if tab === 'values' && initial?.assignment === 'template'}
		<ComputedValuesTab field={initial} valued={inUse} {applies} />
	{:else if tab === 'values' && values && initial}
		<FieldValuesTab field={initial} {values} />
	{/if}
</EditorShell>

{#snippet exportAction()}
	{#if initial}
		<PresetExportButton size="sm" thing={{ kind: 'field', id: initial.id, name: initial.name }} />
	{/if}
{/snippet}

<ConfirmDialog
	bind:open={asking}
	title={wasTemplate ? m.field_switch_changed_title() : m.field_switch_title()}
	description={told(
		replaced,
		() => m.field_switch_text_one({ name: initial?.name ?? '' }),
		(inputs) => m.field_switch_text({ name: initial?.name ?? '', ...inputs })
	)}
	confirmLabel={wasTemplate ? m.field_switch_changed_confirm() : m.field_switch_confirm()}
	destructive={false}
	onconfirm={async () => {
		await store();
		open = false;
	}}
>
	{#if switched}
		<!-- What the job does to the values, counted on those computed for it: none where the person
		     may read none of the documents. -->
		{#if switched.checked > 0}
			<ul class="flex flex-col text-sm">
				{#each [{ count: switched.changed, text: m.field_switch_changed() }, { count: switched.emptied, text: m.field_switch_emptied() }, { count: switched.by_person, text: m.field_switch_by_person() }] as row (row.text)}
					<li class="flex items-baseline gap-3 border-t py-1.5">
						<span class="min-w-9 text-right text-base font-semibold tabular-nums">
							{formatNumber(row.count)}
						</span>
						<span>{row.text}</span>
					</li>
				{/each}
			</ul>
		{/if}
		<p class="text-meta text-muted-foreground">
			{countedOn}
			{m.field_switch_after()}
		</p>
	{/if}
</ConfirmDialog>

{#if initial}
	<ConfirmDialog
		bind:open={recomputing}
		title={m.field_recompute_title({ name: initial.name })}
		description={applies === null
			? m.field_recompute_text_some()
			: applies === 1
				? m.field_recompute_text_one()
				: m.field_recompute_text({ count: formatNumber(applies) })}
		detail={m.field_recompute_detail()}
		confirmLabel={m.field_recompute_confirm()}
		destructive={false}
		onconfirm={recompute}
	/>
{/if}
