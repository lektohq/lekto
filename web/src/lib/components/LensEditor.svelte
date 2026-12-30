<script lang="ts" module>
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import type { LensFilter, LensSort } from '#lib/lenses.ts';
	import type { Layout } from '#lib/listing.ts';

	/** What a new lens takes from the documents page: its filters, words, sort and layout; the
	 * reference of its conditions for their chips, and whether they are known (`lensReady`). */
	export interface LensDraft {
		filter: LensFilter;
		conditionsRef: string | null;
		ready: boolean;
		/** The conditions of the filters cannot be read: nothing to keep (`lensUnreadable`). */
		unreadable: boolean;
		query: string | null;
		sort: LensSort | null;
		sortField: string | null;
		layout: Layout;
	}
</script>

<script lang="ts">
	import { untrack } from 'svelte';
	import Chip from '#lib/components/Chip.svelte';
	import { cn } from '#lib/utils.ts';
	import X from '@lucide/svelte/icons/x';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { cardLines, DUE_SOON_DAYS } from '#lib/card-fields.ts';
	import ActiveFilters from '#lib/components/ActiveFilters.svelte';
	import DocumentCard from '#lib/components/DocumentCard.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import PresetExportButton from '#lib/components/presets/PresetExportButton.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { fieldTypeLabel } from '#lib/fields.ts';
	import { isFiltered } from '#lib/filters.ts';
	import {
		filtersOf,
		type Grouping,
		GROUPING_LABELS,
		GROUPINGS,
		type Lens,
		LENS_LIMITS
	} from '#lib/lenses.ts';
	import {
		FIELD_SORTS,
		LAYOUT_LABELS,
		LAYOUTS,
		LIST_SORTS,
		SORTABLE_TYPES,
		sortLabel
	} from '#lib/listing.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { QUICK_PICKS } from '#lib/period-label.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import OrderList from '#lib/components/OrderList.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';

	type Listed = components['schemas']['ListedDocument'];

	// Add a lens (`initial` null: from the page's filters, words, sort and layout in `draft`) or
	// change one: its name, sort, deadline, grouping, layout and up to three card fields (moved
	// by dragging or with the arrows), with a preview of a card (`sample`, a document of the
	// list); delete one. The filters stand for reading: they are changed in the sidebar.
	let {
		open = $bindable(false),
		initial = null,
		draft,
		lookup,
		sample = null,
		today,
		lenses = [],
		onsaved,
		ondeleted
	}: {
		open?: boolean;
		initial?: Lens | null;
		draft: LensDraft;
		lookup: Lookup;
		sample?: Listed | null;
		today: string;
		/** The user's lenses, which a condition may name. */
		lenses?: readonly { id: string; name: string }[];
		onsaved: (lens: Lens, created: boolean) => void;
		ondeleted: (id: string) => void;
	} = $props();

	let name = $state('');
	// '' as the list sorts; a sort by a field as `field:<id>` or `-field:<id>`.
	let sort = $state('');
	let dueId = $state('');
	let grouping = $state<Grouping>('none');
	let layout = $state<Layout>('grid');
	let cardIds = $state<string[]>([]);

	// The form starts from the lens, or from the page, when the dialog opens, never again while it
	// is open; the page's conditions may become known meanwhile (`draft`).
	let filledFor: string | null = null;
	$effect(() => {
		const key = open ? (initial?.id ?? 'new') : null;
		if (key === filledFor) return;
		filledFor = key;
		if (key !== null) untrack(fill);
	});

	function fill() {
		name = initial?.name ?? '';
		const field = initial ? initial.sort_field_id : draft.sortField;
		const chosen = initial ? initial.sort : draft.sort;
		sort = chosen === null ? '' : field ? `${chosen}:${field}` : chosen;
		dueId = initial?.due_field_id ?? '';
		grouping = initial?.grouping ?? 'none';
		layout = initial?.layout ?? draft.layout;
		cardIds = [...(initial?.card_field_ids ?? [])];
	}

	const filter = $derived(initial?.filter ?? draft.filter);
	const query = $derived(initial ? initial.query : draft.query);
	// The filters as chips; a moving period stands as such above them.
	const shown = $derived({
		...filtersOf(filter, today),
		...(filter.document_period ? { dateFrom: null, dateTo: null, period: null } : {}),
		...(initial ? {} : { conditions: draft.conditionsRef })
	});
	const empty = $derived(!query && !filter.document_period && !isFiltered(shown));
	const fields = $derived(lookup.fields);
	const named = (id: string) => fields.find((field) => field.id === id);
	const sortOptions = $derived([
		{ value: '', label: m.lens_sort_default() },
		...(query ? [{ value: 'relevance', label: sortLabel('relevance') }] : []),
		...LIST_SORTS.map((value) => ({ value, label: sortLabel(value) })),
		// With words no sort by a field.
		...(query
			? []
			: fields
					.filter((field) => SORTABLE_TYPES.includes(field.data_type))
					.flatMap((field) =>
						FIELD_SORTS.map((value) => ({
							value: `${value}:${field.id}`,
							label: sortLabel(value, field)
						}))
					))
	]);
	const dueOptions = $derived([
		{ value: '', label: m.lens_due_none() },
		...fields
			.filter((field) => field.data_type === 'date')
			.map((field) => ({ value: field.id, label: field.name }))
	]);
	const addOptions = $derived([
		{ value: '', label: m.lens_field_add() },
		...fields
			.filter((field) => !cardIds.includes(field.id))
			.map((field) => ({ value: field.id, label: field.name }))
	]);
	const preview = $derived(
		sample
			? cardLines(
					sample.fields,
					cardIds.flatMap((id) => named(id) ?? []),
					dueId || null,
					today
				)
			: []
	);

	/** The deadline field chosen; without one, no grouping by the deadline. */
	function chooseDue(next: string) {
		dueId = next;
		if (!next && grouping === 'due') grouping = 'none';
	}

	async function save() {
		const [key, field] = sort.split(':');
		const body = {
			name: name.trim(),
			sort: (key || null) as LensSort | null,
			sort_field_id: field ?? null,
			grouping,
			layout,
			card_field_ids: cardIds,
			due_field_id: dueId || null
		};
		const saved = initial
			? await unwrap(
					api.PATCH('/api/v1/lenses/{id}', { params: { path: { id: initial.id } }, body })
				)
			: await unwrap(
					api.POST('/api/v1/lenses', {
						body: { ...body, filter: draft.filter, query: draft.query }
					})
				);
		toast.success(m.lens_saved({ name: saved.name }));
		onsaved(saved, initial === null);
	}

	async function remove() {
		if (!initial) return;
		await unwrap(api.DELETE('/api/v1/lenses/{id}', { params: { path: { id: initial.id } } }));
		toast.success(m.lens_deleted());
		open = false;
		ondeleted(initial.id);
	}
</script>

<EditorShell
	bind:open
	title={initial ? m.lens_edit() : m.lens_create()}
	shortTitle={m.lens_short()}
	submitLabel={initial ? m.save() : m.create()}
	disabled={name.trim() === '' || (!initial && !draft.ready)}
	action={save}
	ondelete={initial ? remove : undefined}
	deleteTitle={m.lens_delete({ name: initial?.name ?? '' })}
	deleteDescription={m.lens_delete_confirm()}
	size="xl"
	headAction={initial ? exportAction : undefined}
>
	<div class="grid gap-6 sm:grid-cols-[minmax(0,1fr)_15rem]">
		<div class="flex min-w-0 flex-col gap-5">
			<Field.Field>
				<Field.Label for="lens-name">{m.lens_name()}</Field.Label>
				<Input id="lens-name" bind:value={name} maxlength={LENS_LIMITS.name} required />
			</Field.Field>

			<div class="flex flex-col gap-2">
				<span class="text-sm font-medium">{m.lens_filter()}</span>
				<div class="flex flex-wrap gap-2">
					{#if filter.document_period}
						<Chip variant="selected">
							{m.lens_period_moving({ period: QUICK_PICKS[filter.document_period]() })}
						</Chip>
					{/if}
					{#if query}
						<Chip>{m.lens_query({ words: query })}</Chip>
					{/if}
				</div>
				<ActiveFilters filters={shown} {lookup} {lenses} readonly />
				{#if empty}
					<p class="text-sm text-muted-foreground">{m.lens_filter_none()}</p>
				{/if}
				{#if !initial && draft.unreadable}
					<p class="text-sm text-destructive" role="alert">{m.lens_conditions_unreadable()}</p>
				{/if}
				<p class="text-sm text-muted-foreground">{m.lens_filter_hint()}</p>
			</div>

			<div class="grid gap-4 sm:grid-cols-2">
				<Field.Field>
					<Field.Label for="lens-sort">{m.lens_sort()}</Field.Label>
					<Select id="lens-sort" bind:value={sort} options={sortOptions} />
				</Field.Field>
				<Field.Field>
					<HintLabel
						for="lens-due"
						label={m.lens_due()}
						hint={m.lens_due_hint({ days: formatNumber(DUE_SOON_DAYS) })}
					/>
					<Select id="lens-due" bind:value={() => dueId, chooseDue} options={dueOptions} />
				</Field.Field>
			</div>

			<!-- One way of a few, always one: a bar (web/DESIGN.md, "Tabs and switches"). By the
			     deadline only with one, said below it while there is none. -->
			<div class="flex flex-col gap-2">
				<span id="lens-grouping" class="text-sm font-medium">{m.lens_grouping()}</span>
				<Segmented
					labelledby="lens-grouping"
					bind:value={() => grouping, (next) => (grouping = next as Grouping)}
					options={GROUPINGS.map((value) => ({
						value,
						label: GROUPING_LABELS[value](),
						disabled: value === 'due' && !dueId
					}))}
				/>
				{#if !dueId}
					<p class="text-xs text-muted-foreground">{m.lens_grouping_due_hint()}</p>
				{/if}
			</div>

			<div class="flex flex-col gap-2">
				<span id="lens-layout" class="text-sm font-medium">{m.lens_layout()}</span>
				<Segmented
					labelledby="lens-layout"
					equal
					value={layout}
					options={LAYOUTS.map((value) => ({ value, label: LAYOUT_LABELS[value]() }))}
					onchange={(next) => (layout = next as Layout)}
				/>
			</div>

			<div class="flex flex-col gap-2">
				<span class="flex items-center gap-1">
					<span id="lens-fields" class="text-sm font-medium">{m.lens_fields()}</span>
					<InfoHint text={m.lens_fields_hint()} about={m.lens_fields()} />
				</span>
				<!-- One card, a row per field (web/DESIGN.md, "Cards"). -->
				<OrderList
					bind:items={cardIds}
					key={(id) => id}
					name={(id) => named(id)?.name ?? id}
					labelledby="lens-fields"
					class={cn(cardIds.length === 0 && 'hidden')}
				>
					{#snippet aside(id)}
						{const field = $derived(named(id))}
						{#if field}
							<span class="shrink-0 text-xs text-muted-foreground">
								{fieldTypeLabel(field.data_type)}
							</span>
						{/if}
					{/snippet}
					{#snippet end(id)}
						<IconButton
							size="sm"
							label={m.lens_field_remove({ name: named(id)?.name ?? id })}
							onclick={() => (cardIds = cardIds.filter((entry) => entry !== id))}
						>
							<X aria-hidden="true" />
						</IconButton>
					{/snippet}
				</OrderList>
				{#if cardIds.length < LENS_LIMITS.cardFields}
					<Select
						aria-label={m.lens_field_add()}
						value=""
						options={addOptions}
						onchange={(value) => value && (cardIds = [...cardIds, value])}
						class="h-9 w-full"
					/>
				{/if}
			</div>
		</div>

		{#if sample}
			<div class="hidden flex-col gap-2 sm:flex">
				<span class="flex items-center gap-1">
					<span class="text-sm font-medium">{m.lens_preview()}</span>
					<InfoHint text={m.lens_preview_hint()} about={m.lens_preview()} />
				</span>
				<!-- A picture of a card: the card is a link, which neither the pointer nor the
				     keyboard reaches. -->
				<div inert>
					<DocumentCard document={sample} {lookup} fields={preview} />
				</div>
			</div>
		{/if}
	</div>
</EditorShell>

{#snippet exportAction()}
	{#if initial}
		<PresetExportButton size="sm" thing={{ kind: 'lens', id: initial.id, name: initial.name }} />
	{/if}
{/snippet}
