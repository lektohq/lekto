<script lang="ts">
	import Braces from '@lucide/svelte/icons/braces';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import CodeEditor from '#lib/components/templates/CodeEditor.svelte';
	import TemplateEditor from '#lib/components/templates/TemplateEditor.svelte';
	import { latest } from '#lib/latest.ts';
	import { fieldTypeLabel } from '#lib/fields.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { dateBaseLabel } from '#lib/rules/describe.ts';
	import { dateToApi, type DateNode, type DateSample } from '#lib/rules/model.ts';
	import { previewError, targetParams } from '#lib/templates/preview.ts';
	import {
		otherNames,
		usableFields,
		type TemplatePurpose,
		type TypeKey
	} from '#lib/templates/values.ts';
	import IconButton from '#lib/components/IconButton.svelte';

	type Preview = components['schemas']['TemplatePreviewOut'];

	// A template (Liquid) of a rule or a title pattern in a small field: coloured, with completion
	// after `{{`, `{%` and `|`, red with the reason when the server finds it invalid, and a button
	// to the template editor. `documentType`: undefined for a rule (every field), null for a type
	// not saved yet (the fields for every type, and `extraFields`: those it is created with),
	// else that type's fields. `fields` are the field definitions where the page holds them
	// already (a rule's lookup); without them they are fetched once. `target`: the field a rule's
	// action sets with the template, or the template field it computes (one not saved yet has no
	// id); what it renders is read as that field's type has it. A template field's sees other
	// documents too (`types`: for `related.<key>`; `documentTypes`: the reference's types). A
	// rule's with the trigger `date` (`date`, as the form holds it) sees the day reached
	// (`trigger.*`). With `example` a line under it shows what the template gives with the
	// newest document of the types, or that the rule does not reach it by its date; with the
	// `sample` of that trigger (the document it reaches next) that document is the one shown, in
	// the line and as the editor's first reference. `readonly`: the text only, without the
	// template editor.
	let {
		id,
		value = $bindable(''),
		label,
		documentType,
		extraFields = [],
		fields: given,
		invalid = false,
		maxlength,
		purpose = 'rule',
		steps = [],
		date = null,
		sample = null,
		target = null,
		types = [],
		documentTypes = null,
		example = false,
		readonly = false
	}: {
		id: string;
		value?: string;
		label?: string;
		documentType?: string | null;
		/** Ids of fields the template may use besides `documentType`'s. */
		extraFields?: readonly string[];
		/** Every field definition, when the page has them; fetched otherwise. */
		fields?: readonly FieldDefinition[];
		invalid?: boolean;
		/** The longest template the API takes. */
		maxlength: number;
		/** A webhook's body: more values, rendered as it is, and it has to make JSON. */
		purpose?: TemplatePurpose;
		/** A rule's step: the names of the steps before it that ask (`steps.<name>`). */
		steps?: readonly string[];
		/** A rule's with the trigger `date`: that trigger, as the form holds it. */
		date?: DateNode | null;
		/** A rule's with the trigger `date`: the document it reaches next, in place of the newest. */
		sample?: DateSample | null;
		/** The field the template sets (a rule's action) or computes (a template field). */
		target?: FieldDefinition | null;
		/** A template field's: the document types, for `related.<key>`. */
		types?: readonly TypeKey[];
		/** A template field's: the types whose documents the reference is chosen from first. */
		documentTypes?: readonly string[] | null;
		/** Show under it what the template gives with the newest document of the types. */
		example?: boolean;
		/** Shown, never changed (an editor the person may only read). */
		readonly?: boolean;
	} = $props();

	let loaded = $state<FieldDefinition[]>([]);
	let error = $state<string | null>(null);
	// With `example`: the newest document of the types, and what the template gives with it.
	let reference = $state<{ id: string; title: string } | null>(null);
	let shown = $state<Preview | null>(null);
	let editing = $state(false);

	const fields = $derived(given ?? loaded);
	// The fields of the document's type; a template field does not read itself, only its value
	// in the document before in the series.
	const typed = $derived(
		fields.filter(
			(field) => usableFields([field], documentType).length > 0 || extraFields.includes(field.id)
		)
	);
	const usable = $derived(
		purpose === 'field' && target?.id ? typed.filter((field) => field.id !== target.id) : typed
	);
	// What a template field sees of other documents: a related one has the fields of its type.
	const others = $derived(purpose === 'field' ? otherNames(types, fields, typed) : []);

	// The fields, unless given; an answer after the field is gone changes nothing.
	$effect(() => {
		if (given) return;
		let current = true;
		void unwrap(api.GET('/api/v1/fields')).then(
			(found) => {
				if (current) loaded = found;
			},
			() => {
				if (current) loaded = [];
			}
		);
		return () => {
			current = false;
		};
	});

	// With `example`: the sample of the trigger if there is one, else the newest document of the
	// types (else of any), once they are known.
	$effect(() => {
		if (!example) return;
		if (sample) {
			reference = { id: sample.document_id, title: sample.title };
			return;
		}
		const kinds = documentTypes?.length ? [...documentTypes] : documentType ? [documentType] : [];
		let current = true;
		const newest = async (types: string[]) =>
			(
				await unwrap(
					api.GET('/api/v1/documents', {
						params: { query: { limit: 1, document_type_id: types.length ? types : undefined } }
					})
				)
			).items[0];
		void (async () => {
			try {
				const found = (kinds.length ? await newest(kinds) : undefined) ?? (await newest([]));
				if (current) reference = found ? { id: found.id, title: found.title } : null;
			} catch {
				if (current) reference = null;
			}
		})();
		return () => {
			current = false;
		};
	});

	// The server's check, a moment after typing stops; the answer to an older template is
	// dropped once a newer one is asked about.
	const checked = latest();
	$effect(() => {
		const template = value.trim();
		const kind = documentType ?? null;
		const field = target;
		const document = example ? (reference?.id ?? null) : null;
		const trigger = date ? dateToApi(date) : null;
		const current = checked();
		if (!template) {
			error = null;
			shown = null;
			return;
		}
		const timer = setTimeout(() => {
			void unwrap(
				api.POST('/api/v1/templates/preview', {
					body: {
						template,
						document_type_id: kind,
						purpose,
						...targetParams(field),
						...(document ? { document_id: document } : {}),
						...(trigger ? { date: trigger } : {})
					}
				})
			).then(
				(found) => {
					if (!current()) return;
					shown = document ? found : null;
					// Text that uses no value is read at once: one its field cannot take is refused.
					error =
						previewError(found) ??
						(found.unreadable && field
							? m.template_unreadable({ type: fieldTypeLabel(field.data_type) })
							: null);
				},
				() => {
					if (!current()) return;
					error = null;
					shown = null;
				}
			);
		}, 400);
		return () => clearTimeout(timer);
	});
</script>

<div class="flex flex-col gap-1.5">
	<div class="flex items-start gap-1">
		<CodeEditor
			{id}
			bind:value
			{label}
			reason={error}
			fields={usable}
			invalid={invalid || error !== null}
			{maxlength}
			{purpose}
			{steps}
			dated={date !== null}
			{others}
			{readonly}
			class="min-w-0 flex-1"
		/>
		{#if !readonly}
			<IconButton
				class="shrink-0"
				label={m.template_editor_open()}
				onclick={() => (editing = true)}
			>
				<Braces aria-hidden="true" />
			</IconButton>
		{/if}
	</div>
	<p class="text-sm text-destructive" class:hidden={!error} aria-live="polite">
		{error ?? ''}
	</p>
	{#if example && reference && shown && !error}
		<!-- What it gives with the newest document of the types: as the field reads it. -->
		<p class="text-sm break-words text-muted-foreground">
			{#if shown.undated && date}
				{m.template_undated({ title: reference.title, base: dateBaseLabel(date, { fields }) })}
			{:else if shown.missing}
				{m.template_missing({ title: reference.title, value: shown.missing })}
			{:else if shown.rendered !== null && shown.rendered !== undefined}
				{m.template_preview({ title: reference.title })}
				<span class="font-medium text-foreground">
					{target && shown.read !== null && shown.read !== undefined
						? fieldText(shown.read, target)
						: shown.rendered}
				</span>
			{/if}
		</p>
	{/if}
</div>

<TemplateEditor
	bind:open={editing}
	{value}
	{label}
	{documentType}
	fields={usable}
	{maxlength}
	{purpose}
	{steps}
	{date}
	{sample}
	{target}
	{types}
	{others}
	{documentTypes}
	onapply={(next) => (value = next)}
/>
