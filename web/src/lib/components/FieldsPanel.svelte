<script lang="ts">
	import Globe from '@lucide/svelte/icons/globe';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { BASE } from '#lib/base.ts';
	import Chip from '#lib/components/Chip.svelte';
	import CutText from '#lib/components/CutText.svelte';
	import FactLine, { type Fact } from '#lib/components/FactLine.svelte';
	import FieldTypeTile from '#lib/components/FieldTypeTile.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import MasterPages from '#lib/components/MasterPages.svelte';
	import MasterRow from '#lib/components/MasterRow.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import Segmented, { type Segment } from '#lib/components/Segmented.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { desktop } from '#lib/desktop.svelte.ts';
	import { describeError } from '#lib/errors.ts';
	import { FIELD_TYPE_LOOK } from '#lib/field-type-look.ts';
	import { FIELD_TYPES, fieldTypeLabel, isFieldType, type FieldType } from '#lib/fields.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { fieldMatches } from '#lib/master-search.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { type Item, KINDS } from '#lib/masterdata-api.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { scope } from '#lib/scope.svelte.ts';
	import * as Card from '#lib/components/ui/card/index.ts';

	// The field definitions in their order (by position, the same by name), found by the search of
	// the page and of the data type the URL names (`?tab=fields&data_type=amount`), a page at a
	// time (`MasterPages`). A row is built as a document type's (`MasterRow` with `columns`): the
	// tile of its data type, the name and under it what belongs in it; on a desktop the types it
	// applies to (filled where it is required, outlined where optional; the types with the most
	// documents first) and what else it holds ("Position 5 · von Hand") in columns of their own,
	// narrower all of it in the line under the name; on a phone the first type and what belongs in
	// it. The key templates use stands in the editor.
	let { query = '' }: { query?: string } = $props();
	// Who may not maintain the fields opens one to see it, not to change it.
	const viewing = $derived(!session.may('manage:fields'));

	let fields = $state<FieldDefinition[] | null>(null);
	let types = $state<Item[]>([]);
	let problem = $state<string | null>(null);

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
		void goto(value === '' ? '?tab=fields' : `?tab=fields&data_type=${value}`, { reset: false });
	}

	const begin = latest();
	async function load() {
		const current = begin();
		try {
			const found = await Promise.all([
				unwrap(
					api.GET('/api/v1/fields', {
						params: { query: { document_counts: true, all_users: scope.query } }
					})
				),
				KINDS['document-types'].list({ counts: true, allUsers: scope.allUsers })
			]);
			if (!current()) return;
			[fields, types] = found;
			problem = null;
		} catch (failure) {
			if (current()) problem = describeError(failure);
		}
	}
	// Again after a dialog saved (wherever it was opened), and with another scope.
	$effect(() => {
		void masterDataDialogs.changed;
		void scope.allUsers;
		void load();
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
		{problem}
		loading={!fields}
		empty={listed.length > 0
			? null
			: fields?.length === 0
				? m.master_none()
				: m.assignment_none_found()}
		onretry={load}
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
						{@const uses = usesOf(field)}
						{@const about = aboutOf(field)}
						{@const facts = factsOf(field)}
						<MasterRow
							columns
							onopen={() => masterDataDialogs.open('fields', field)}
							editLabel={viewing
								? m.master_view({ name: field.name })
								: m.master_edit({ name: field.name })}
							{viewing}
							usage={[{ count: field.document_count, href: `${BASE}/documents?field=${field.id}` }]}
						>
							{#snippet lead()}
								<FieldTypeTile
									type={field.data_type}
									class="max-sm:size-10 max-sm:[&_svg]:size-5"
								/>
							{/snippet}
							{#if phone.current}
								<span class="line-clamp-2 break-words">{field.name}</span>
								{#if uses.length > 0 || about}
									<span
										class="flex min-h-6 w-full min-w-0 items-center gap-1.5 text-sm text-muted-foreground"
									>
										{#if uses.length > 0}
											<span class="flex max-w-2/3 shrink-0 items-center gap-1.5">
												{@render typeChips(uses, 1)}
											</span>
										{/if}
										{#if about}<span class="min-w-0 truncate">{about}</span>{/if}
									</span>
								{/if}
							{:else if desktop.current}
								<span class="flex w-full min-w-0 items-center gap-3">
									<span class="flex min-w-0 flex-1 flex-col gap-1">
										<CutText text={field.name} class="truncate" />
										{#if about}
											<span class="truncate text-sm text-muted-foreground">{about}</span>
										{/if}
									</span>
									<span class="flex w-72 shrink-0 items-center gap-1.5 overflow-hidden">
										{@render typeChips(uses, 2)}
									</span>
									<span class="w-44 shrink-0 truncate text-sm text-muted-foreground">
										<FactLine {facts} />
									</span>
								</span>
							{:else}
								<CutText text={field.name} class="w-full truncate" />
								{#if uses.length > 0 || about || facts.length > 0}
									<span
										class="flex min-h-6 w-full min-w-0 items-center gap-2 text-sm text-muted-foreground"
									>
										{#if uses.length > 0}
											<span class="flex max-w-2/3 shrink-0 items-center gap-1.5">
												{@render typeChips(uses, 2)}
											</span>
										{/if}
										<span class="min-w-0 truncate">
											<FactLine facts={about ? [{ text: about }, ...facts] : facts} />
										</span>
									</span>
								{/if}
							{/if}
						</MasterRow>
					{/each}
				</Card.Root>
			{/snippet}
		</MasterPages>
	</PanelState>
</div>

<!-- The first `room` types a field applies to as chips, filled where it is required, outlined
     where it is optional (said in words to a screen reader); the count of the others after them.
     Not yet for any type: that in words. -->
{#snippet typeChips(uses: Use[], room: number)}
	{#if uses.length === 0}
		<span class="truncate text-sm text-muted-foreground">{m.field_def_no_type()}</span>
	{/if}
	{#each uses.slice(0, room) as use (use.id)}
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
	{/each}
	{#if uses.length > room}
		<Tip
			text={uses
				.slice(room)
				.map((use) => (use.required ? m.field_def_required_in({ scope: use.name }) : use.name))
				.join(', ')}
		>
			{#snippet children(props)}
				<span {...props} class="shrink-0 text-xs">
					{m.master_groups_more({ count: formatNumber(uses.length - room) })}
				</span>
			{/snippet}
		</Tip>
	{/if}
{/snippet}
