<script lang="ts">
	import Globe from '@lucide/svelte/icons/globe';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { tabLink } from '#lib/addresses.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import Chip from '#lib/components/Chip.svelte';
	import type { Fact } from '#lib/components/FactLine.svelte';
	import FieldTypeTile from '#lib/components/FieldTypeTile.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import MasterPages from '#lib/components/MasterPages.svelte';
	import MasterItemRow from '#lib/components/MasterItemRow.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import Segmented, { type Segment } from '#lib/components/Segmented.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { without } from '#lib/entries.ts';
	import { FIELD_TYPE_LOOK } from '#lib/field-type-look.ts';
	import { FIELD_TYPES, fieldTypeLabel, isFieldType, type FieldType } from '#lib/fields.ts';
	import { documentsLink } from '#lib/filters.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { loader } from '#lib/loader.svelte.ts';
	import { fieldMatches } from '#lib/master-search.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { type Item, KINDS } from '#lib/masterdata-api.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scope } from '#lib/scope.svelte.ts';
	import * as Card from '#lib/components/ui/card/index.ts';

	// The field definitions in their order (by position, the same by name), found by the search of
	// the page and of the data type the URL names (`?tab=fields&data_type=amount`), a page at a
	// time (`MasterPages`). A row is built as a document type's (`MasterItemRow`): the tile of its
	// data type, what belongs in it, the types it applies to (filled where it is required, outlined
	// where optional; the types with the most documents first) and what else it holds ("Position 5 ·
	// von Hand"). The key templates use stands in the editor.
	let { query = '' }: { query?: string } = $props();
	// Who may not maintain the fields opens one to see it, not to change it.
	const viewing = $derived(!session.may('manage:fields'));

	let fields = $state<FieldDefinition[] | null>(null);
	let types = $state<Item[]>([]);

	const dataType = $derived.by((): FieldType | null => {
		const wanted = page.url.searchParams.get('data_type');
		return isFieldType(wanted) ? wanted : null;
	});
	const found = $derived(
		(fields ?? []).filter((field) => query.trim() === '' || fieldMatches(field, query))
	);
	const listed = $derived(
		dataType === null ? found : found.filter((field) => field.data_type === dataType)
	);

	/** All, then each data type some field has (the chosen one always), with what the search
	 * finds of it. */
	const choices = $derived.by((): Segment[] => {
		const count = (size: number) => (fields ? formatNumber(size) : undefined);
		const used = new Set((fields ?? []).map((field) => field.data_type));
		return [
			{ value: '', label: m.field_types_all(), count: count(found.length) },
			...FIELD_TYPES.filter((type) => used.has(type) || type === dataType).map((type) => ({
				value: type,
				label: fieldTypeLabel(type),
				icon: FIELD_TYPE_LOOK[type].icon,
				count: count(found.filter((field) => field.data_type === type).length)
			}))
		];
	});

	function choose(value: string) {
		void goto(tabLink('fields', value === '' ? {} : { data_type: value }), { reset: false });
	}

	const list = loader(
		() =>
			Promise.all([
				unwrap(
					api.GET('/api/v1/fields', {
						params: { query: { document_counts: true, all_users: scope.query } }
					})
				),
				KINDS['document-types'].list({ counts: true, allUsers: scope.allUsers })
			]),
		(found) => ([fields, types] = found)
	);
	masterDataDialogs.onDeleted((id) => (fields &&= without(fields, id)));
	// Again after a dialog saved (wherever it was opened), and with another scope.
	$effect(() => {
		void masterDataDialogs.changed;
		void scope.allUsers;
		void list.load();
	});

	const typeById = $derived(new Map(types.map((type) => [type.id, type])));

	interface Use {
		id: string;
		name: string;
		icon: string | null;
		required: boolean;
	}

	/** Where a field applies: every type, or its types, those with the most documents first. */
	function usesOf(field: FieldDefinition): Use[] {
		if (field.document_type_ids === null) {
			return [{ id: '', name: m.field_def_all_types(), icon: null, required: field.required }];
		}
		const documents = (id: string) => typeById.get(id)?.document_count ?? 0;
		return [...field.document_type_ids]
			.sort((a, b) => documents(b) - documents(a) || nameOf(a).localeCompare(nameOf(b)))
			.map((id) => ({
				id,
				name: nameOf(id),
				icon: typeById.get(id)?.icon ?? null,
				required: field.required_document_type_ids.includes(id)
			}));
	}

	function nameOf(id: string): string {
		return typeById.get(id)?.name ?? id;
	}

	/** The types a row has no room for, for its tooltip. */
	const rest = (uses: Use[]) =>
		uses
			.map((use) => (use.required ? m.field_def_required_in({ scope: use.name }) : use.name))
			.join(', ');

	/** What belongs in a field: its description, else its choices. */
	function aboutOf(field: FieldDefinition): string | null {
		return field.description || (field.choices.length > 0 ? field.choices.join(', ') : null);
	}

	/** What else it holds: a position other than 0, a value set by hand or computed. */
	function factsOf(field: FieldDefinition): Fact[] {
		const facts: Fact[] = [];
		if (field.position !== 0) {
			facts.push({ text: m.field_def_position_short({ position: formatNumber(field.position) }) });
		}
		if (field.assignment === 'manual') facts.push({ text: m.field_def_manual_short() });
		if (field.assignment === 'template') facts.push({ text: m.field_def_template_short() });
		return facts;
	}
</script>

<div class="flex flex-col gap-3 sm:gap-4">
	<!-- One data type of a few, always one: a bar with counts, as the kinds of the tags; what a
	     filled and an outlined type mean behind the info button beside it (web/DESIGN.md,
	     "Master data tabs"). On a phone the bar scrolls beside it. -->
	<div class="flex max-w-full min-w-0 items-center gap-1.5">
		<Segmented
			label={m.field_def_type()}
			class="min-w-0"
			value={dataType ?? ''}
			options={choices}
			onchange={choose}
		/>
		<InfoHint text={m.field_types_hint()} about={m.master_types()} />
	</div>

	<PanelState
		problem={list.problem}
		loading={!fields}
		empty={listed.length > 0
			? null
			: fields?.length === 0
				? m.master_none()
				: m.assignment_none_found()}
		onretry={list.load}
	>
		<MasterPages items={listed} table="fields" {query}>
			{#snippet children(shown)}
				<Card.Root
					as="ul"
					size="flush"
					class="divide-y overflow-hidden"
					aria-label={m.master_fields()}
				>
					{#each shown as field (field.id)}
						<MasterItemRow
							name={field.name}
							about={aboutOf(field)}
							facts={factsOf(field)}
							chips={usesOf(field)}
							{chip}
							{rest}
							noChips={m.field_def_no_type()}
							chipsWidth="w-72"
							factsWidth="w-44"
							{viewing}
							usage={{ count: field.document_count, href: documentsLink({ field: field.id }) }}
							onopen={() => masterDataDialogs.open('fields', field)}
						>
							{#snippet lead()}
								<FieldTypeTile
									type={field.data_type}
									class="max-sm:size-10 max-sm:[&_svg]:size-5"
								/>
							{/snippet}
						</MasterItemRow>
					{/each}
				</Card.Root>
			{/snippet}
		</MasterPages>
	</PanelState>
</div>

<!-- A type a field applies to, filled where it is required, outlined where it is optional (said
     in words to a screen reader). -->
{#snippet chip(use: Use)}
	<Chip size="sm" variant={use.required ? 'neutral' : 'outline'}>
		{#snippet icon()}
			{#if use.id === ''}
				<Globe class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
			{:else}
				<TypeIcon icon={use.icon} class="size-3.5 shrink-0 text-brand" />
			{/if}
		{/snippet}
		{use.name}<span class="sr-only">
			{` (${use.required ? m.field_def_required_short() : m.field_def_optional_short()})`}
		</span>
	</Chip>
{/snippet}
