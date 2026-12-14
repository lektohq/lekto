<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-rules.md`.
	import { untrack } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import CodeEditor from '#lib/components/templates/CodeEditor.svelte';
	import ReferencePicker, {
		type Reference
	} from '#lib/components/templates/ReferencePicker.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Card } from '#lib/components/ui/card/index.ts';
	import * as Sheet from '#lib/components/ui/sheet/index.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { CloseGuard } from '#lib/close-guard.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import { fieldTypeLabel } from '#lib/fields.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { dateBaseLabel } from '#lib/rules/describe.ts';
	import { dateToApi, type DateNode, type DateSample } from '#lib/rules/model.ts';
	import { previewError } from '#lib/templates/preview.ts';
	import type { EditorHandle } from '#lib/templates/codemirror.ts';
	import { TEMPLATES_GUIDE } from '#lib/templates/guide.ts';
	import { filterChipsFor, insertFilter, insertValue } from '#lib/templates/liquid.ts';
	import { targetParams } from '#lib/templates/preview.ts';
	import ComputedBadge from '#lib/components/ComputedBadge.svelte';
	import {
		factNames,
		isList,
		TEMPLATE_NAMES,
		TEMPLATE_NAME_LABELS,
		TRIGGER_TEMPLATE_NAMES,
		TRIGGER_TEMPLATE_NAME_LABELS,
		WEBHOOK_TEMPLATE_NAMES,
		WEBHOOK_TEMPLATE_NAME_LABELS,
		stepNames,
		type TemplatePurpose,
		type TypeKey
	} from '#lib/templates/values.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { mergeProps } from 'bits-ui';

	type Preview = components['schemas']['TemplatePreviewOut'];

	// The template editor, from the right: the template large, shown with a reference document;
	// its values and fields to insert with a click, each with what the document has; filters as
	// chips; the result below. "Apply" hands the template back, closing it drops the draft. The
	// editor takes the focus itself once loaded. A template field's (`purpose` `field`) shows what
	// it sees of other documents too: the one before in the series, the related ones by type. A
	// rule's with the trigger `date` shows the day the reference document reaches by it, at first
	// that of its `sample`, the document the trigger reaches next (the picker changes it).
	let {
		open = $bindable(false),
		value,
		label,
		documentType,
		fields,
		maxlength,
		purpose = 'rule',
		steps = [],
		date = null,
		sample = null,
		target = null,
		types = [],
		others = [],
		documentTypes = null,
		onapply
	}: {
		open?: boolean;
		value: string;
		label?: string;
		documentType?: string | null;
		fields: readonly FieldDefinition[];
		/** The longest template the API takes. */
		maxlength: number;
		/** A webhook's body: more values, rendered as it is (JSON). */
		purpose?: TemplatePurpose;
		/** A rule's step: the names of the steps before it that ask (`steps.<name>`). */
		steps?: readonly string[];
		/** A rule's with the trigger `date`: that trigger, as the form holds it. */
		date?: DateNode | null;
		/** A rule's with the trigger `date`: the document it reaches next, the first reference. */
		sample?: DateSample | null;
		/** The field the template sets (a rule's action) or computes (a template field; one not
		 * saved yet has no id): the result is read as its type has it. */
		target?: FieldDefinition | null;
		/** A template field's: the document types, for `related.<key>`. */
		types?: readonly TypeKey[];
		/** A template field's: what it sees of other documents, with every field they may have
		 * (`otherNames`). */
		others?: readonly { name: string; label: string }[];
		/** A template field's: the types whose documents the reference is chosen from first. */
		documentTypes?: readonly string[] | null;
		onapply: (value: string) => void;
	} = $props();

	const id = $props.id();
	let draft = $state('');
	let handle = $state<EditorHandle | null>(null);
	let reference = $state<Reference | null>(null);
	let preview = $state<Preview | null>(null);

	// The sample becomes the reference as it first comes and when it is another document; a
	// document the person chose stays until then.
	let seeded: string | null = null;
	$effect(() => {
		const found = sample;
		if (!found) {
			seeded = null;
			return;
		}
		if (found.document_id === seeded) return;
		seeded = found.document_id;
		reference = { id: found.document_id, title: found.title, filename: '' };
	});

	// Escape, a click beside the sheet and its X ask before a changed draft is dropped
	// (`lib/close-guard.svelte.ts`); "Abbrechen" drops it at once.
	const guard = new CloseGuard();

	$effect(() => {
		if (open) {
			draft = untrack(() => value);
			// Not the last opening's result while the new one is asked for.
			preview = null;
			guard.start();
		}
	});

	// The template with the reference document, a moment after typing stops; the answer to an
	// older draft is dropped once a newer one is asked about.
	const previewed = latest();
	$effect(() => {
		if (!open) return;
		const template = draft;
		const document = reference?.id ?? null;
		const kind = documentType ?? null;
		const field = target;
		const trigger = date ? dateToApi(date) : null;
		const current = previewed();
		const timer = setTimeout(() => {
			void unwrap(
				api.POST('/api/v1/templates/preview', {
					body: {
						template,
						document_id: document,
						document_type_id: kind,
						purpose,
						...targetParams(field),
						...(trigger ? { date: trigger } : {})
					}
				})
			).then(
				(found) => {
					if (current()) preview = found;
				},
				() => {
					if (current()) preview = null;
				}
			);
		}, 300);
		return () => clearTimeout(timer);
	});

	const chips = $derived(filterChipsFor(purpose));

	// The facts the reference document has, with their names (the preview gives their values).
	const factLabels = new Map(factNames().map((fact) => [fact.name, fact.label]));
	const shownFacts = $derived(
		Object.keys(preview?.values ?? {})
			.filter((path) => path.startsWith('facts.'))
			.map((path) => ({ name: path, label: factLabels.get(path) ?? path }))
	);

	// What a template field's template sees of other documents: the one before in the series
	// with the fields, and the related ones of the types the reference document has or documents
	// refer to.
	const series = $derived([
		{ name: 'series.previous.title', label: m.template_value_previous_document() },
		...others.filter(
			(other) =>
				other.name === 'series.previous.document_date' ||
				other.name.startsWith('series.previous.field.')
		)
	]);
	const relatedTypes = $derived(
		types.filter(
			(type) =>
				type.relation_target ||
				Object.keys(preview?.values ?? {}).some((path) => path.startsWith(`related.${type.key}.`))
		)
	);

	function insert(path: string) {
		handle?.edit((text, from, to) => insertValue(text, from, to, path, isList(path)));
	}

	function filter(text: string) {
		handle?.edit((current, from, to) => insertFilter(current, from, to, text));
	}

	function apply() {
		onapply(draft);
		open = false;
	}
</script>

<Sheet.Root
	bind:open={() => open, (next) => (next || guard.wants(draft !== value)) && (open = next)}
>
	<Sheet.Content
		side="right"
		class="gap-0 pt-[env(safe-area-inset-top)] data-[side=right]:w-full data-[side=right]:sm:max-w-2xl"
		onOpenAutoFocus={(event) => event.preventDefault()}
	>
		<Sheet.Header class="border-b">
			<Sheet.Title>{m.template_editor()}</Sheet.Title>
			{#if label}<Sheet.Description>{label}</Sheet.Description>{/if}
		</Sheet.Header>
		<div class="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
			<div class="flex flex-col gap-2">
				<CodeEditor
					id="{id}-template"
					bind:value={draft}
					bind:handle
					label={m.template_editor()}
					{fields}
					{maxlength}
					{purpose}
					{steps}
					dated={date !== null}
					{others}
					invalid={Boolean(preview?.error)}
					large
					autofocus
				/>
				<!-- Wrapped rows stand apart on a phone. -->
				<div class="flex flex-wrap items-center gap-1 max-sm:gap-y-3">
					<span class="mr-1 text-xs text-muted-foreground">{m.template_filters()}</span>
					{#each chips as chip (chip.name)}
						<!-- What it inserts, on hover. -->
						<Tooltip.Root>
							<Tooltip.Trigger>
								{#snippet child({ props })}
									<Button
										{...mergeProps(props, { onclick: () => filter(chip.insert) })}
										variant="outline"
										size="sm"
										class="font-mono"
									>
										{chip.name}
									</Button>
								{/snippet}
							</Tooltip.Trigger>
							<Tooltip.Content class="font-mono">{chip.insert}</Tooltip.Content>
						</Tooltip.Root>
					{/each}
					<a
						href={TEMPLATES_GUIDE}
						target="_blank"
						rel="noopener noreferrer"
						class="ml-auto text-xs text-brand underline-offset-2 hover:underline"
					>
						{m.template_guide()}
					</a>
				</div>
			</div>

			<div class="flex flex-col gap-1.5">
				<span class="text-sm font-medium">{m.template_reference()}</span>
				<ReferencePicker bind:value={reference} {documentType} {documentTypes} />
			</div>

			<section class="flex flex-col gap-1.5" aria-labelledby="{id}-values">
				<SectionTitle size="card" level={3} id="{id}-values">{m.template_values()}</SectionTitle>
				<Card as="ul" size="flush" class="divide-y overflow-hidden">
					{#each TEMPLATE_NAMES as name (name)}
						{@render row(name, TEMPLATE_NAME_LABELS[name]())}
					{/each}
					{#if date}
						{#each TRIGGER_TEMPLATE_NAMES as name (name)}
							{@render row(name, TRIGGER_TEMPLATE_NAME_LABELS[name]())}
						{/each}
					{/if}
					{#each stepNames(steps) as step (step.name)}
						<!-- An answer is only known when the step asks: no value to show. -->
						{@render row(step.name, step.label, true)}
					{/each}
					{#if purpose === 'webhook'}
						{#each WEBHOOK_TEMPLATE_NAMES as name (name)}
							<!-- Event and rule are only known when it happens: no value to show. -->
							{@render row(
								name,
								WEBHOOK_TEMPLATE_NAME_LABELS[name](),
								name.startsWith('event.') || name.startsWith('rule.')
							)}
						{/each}
					{/if}
				</Card>
			</section>
			<section class="flex flex-col gap-1.5" aria-labelledby="{id}-facts">
				<SectionTitle size="card" level={3} id="{id}-facts">{m.template_facts()}</SectionTitle>
				<!-- Those the document shows; all of them by typing `facts.` in the editor. -->
				<Card as="ul" size="flush" class="divide-y overflow-hidden">
					{#each shownFacts as fact (fact.name)}
						{@render row(fact.name, fact.label)}
					{/each}
					<!-- A list: no value to show. -->
					{@render row('fact_list', m.template_value_fact_list(), true)}
				</Card>
			</section>
			{#if fields.length > 0}
				<section class="flex flex-col gap-1.5" aria-labelledby="{id}-fields">
					<SectionTitle size="card" level={3} id="{id}-fields">{m.template_fields()}</SectionTitle>
					<Card as="ul" size="flush" class="divide-y overflow-hidden">
						{#each fields as field (field.id)}
							{@render row(
								`field.${field.key}`,
								field.name,
								false,
								field.assignment === 'template'
							)}
						{/each}
					</Card>
				</section>
			{/if}
			{#if purpose === 'field'}
				<section class="flex flex-col gap-1.5" aria-labelledby="{id}-series">
					<SectionTitle
						size="card"
						level={3}
						id="{id}-series"
						tip={{ name: m.template_series(), text: m.template_series_info() }}
					>
						{m.template_series()}
					</SectionTitle>
					<Card as="ul" size="flush" class="divide-y overflow-hidden">
						{#each series as other (other.name)}
							{@render row(other.name, other.label)}
						{/each}
					</Card>
				</section>
				<section class="flex flex-col gap-1.5" aria-labelledby="{id}-related">
					<SectionTitle
						size="card"
						level={3}
						id="{id}-related"
						tip={{ name: m.template_related(), text: m.template_related_info() }}
					>
						{m.template_related()}
					</SectionTitle>
					{#if relatedTypes.length === 0}
						<EmptyNote size="line">{m.template_related_none()}</EmptyNote>
					{:else}
						<Card as="ul" size="flush" class="divide-y overflow-hidden">
							{#each relatedTypes as type (type.id)}
								{@render row(
									`related.${type.key}.title`,
									m.template_value_related_document({ type: type.name })
								)}
								<!-- A list of documents: no value to show. -->
								{@render row(
									`related_list.${type.key}`,
									m.template_value_related_list({ type: type.name }),
									true
								)}
							{/each}
						</Card>
					{/if}
				</section>
			{/if}
		</div>
		<Sheet.Footer class="gap-3 border-t pb-[max(1rem,env(safe-area-inset-bottom))]">
			<div class="min-h-5 text-sm break-words" aria-live="polite">
				{#if preview?.error}
					<span class="text-destructive">{previewError(preview)}</span>
				{:else if !reference}
					<span class="text-muted-foreground">{m.template_preview_none()}</span>
				{:else if preview?.undated && date}
					<span class="text-muted-foreground">
						{m.template_undated({ title: reference.title, base: dateBaseLabel(date, { fields }) })}
					</span>
				{:else if preview?.missing}
					<span class="text-muted-foreground">
						{m.template_missing({ title: reference.title, value: preview.missing })}
					</span>
				{:else if preview?.rendered !== undefined && preview?.rendered !== null}
					<span class="text-muted-foreground">
						{m.template_preview({ title: reference.title })}
					</span>
					{#if purpose === 'webhook'}
						<pre
							class="mt-1 max-h-48 overflow-auto rounded-lg border bg-secondary p-2 font-mono text-xs whitespace-pre-wrap">{preview.rendered}</pre>
					{:else}
						<span class="font-medium">{preview.rendered}</span>
					{/if}
					{#if target && target.data_type !== 'text' && preview.rendered !== ''}
						<!-- What the field gets: the rendered text read as its type has it. -->
						{#if preview.unreadable}
							<span class="block text-destructive">
								{m.template_unreadable({ type: fieldTypeLabel(target.data_type) })}
							</span>
						{:else if preview.read !== null && preview.read !== undefined}
							<span class="block text-muted-foreground">
								{m.template_read({ type: fieldTypeLabel(target.data_type) })}
								<span class="font-medium text-foreground">{fieldText(preview.read, target)}</span>
							</span>
						{/if}
					{/if}
				{/if}
			</div>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" onclick={() => (open = false)}>{m.cancel()}</Button>
				<Button onclick={apply}>{m.template_editor_apply()}</Button>
			</div>
		</Sheet.Footer>
	</Sheet.Content>
</Sheet.Root>

<ConfirmDialog
	bind:open={guard.asking}
	title={m.unsaved_title()}
	description={m.unsaved_hint()}
	confirmLabel={m.unsaved_discard()}
	onconfirm={async () => {
		open = false;
	}}
/>

{#snippet row(path: string, name: string, unknown = false, computed = false)}
	{@const shown = preview?.values && !unknown ? (preview.values[path] ?? null) : undefined}
	<li>
		<button
			type="button"
			class="grid w-full grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 px-3 py-1.5 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:-outline-offset-2 max-sm:min-h-11 max-sm:content-center sm:grid-cols-[9rem_minmax(0,11rem)_minmax(0,1fr)]"
			aria-label={m.template_insert({ name })}
			onclick={() => insert(path)}
		>
			<span class="flex min-w-0 items-center gap-1.5">
				<span class="truncate">{name}</span>
				{#if computed}<ComputedBadge />{/if}
			</span>
			<span class="tpl-variable truncate font-mono text-xs">{path}</span>
			{#if shown !== undefined}
				<span
					class="col-span-2 truncate text-muted-foreground sm:col-span-1 {shown === null
						? 'italic'
						: ''}"
				>
					{shown ?? m.template_no_value()}
				</span>
			{/if}
		</button>
	</li>
{/snippet}
