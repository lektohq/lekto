<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { components } from '#lib/api/schema.ts';
	import Chip from '#lib/components/Chip.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import FacetChips, { type ChipItem } from '#lib/components/FacetChips.svelte';
	import FactFilter from '#lib/components/FactFilter.svelte';
	import FilterDialog from '#lib/components/FilterDialog.svelte';
	import FilterSearch from '#lib/components/FilterSearch.svelte';
	import FilterValues, { type FilterValue } from '#lib/components/FilterValues.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import PeriodFacet from '#lib/components/PeriodFacet.svelte';
	import PeriodInput from '#lib/components/PeriodInput.svelte';
	import Select from '#lib/components/Select.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { filterChips, type FilterChip, type FilterKind } from '#lib/filter-chips.ts';
	import { fieldValues, isFiltered, NO_FILTERS, withField, type Filters } from '#lib/filters.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { spaceLabel, type Lookup, type TagScope } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { below, ofScope, pathLabel } from '#lib/tags.ts';

	type Facets = components['schemas']['DocumentFacetsOut'];
	type ValueCount = components['schemas']['ValueCount'];
	type Kind = Exclude<FilterKind, 'period'>;

	// The filters of the documents (web/DESIGN.md, "Filter bar"), beside the list (or in a sheet
	// on a phone), as one card: a search over every value, the period, then a row for each kind (contact, type, topic, tags,
	// the rest) with what is chosen as chips that let it go, and a "›" that opens every value of
	// the kind in a dialog; at the foot how many documents the filters leave of all and a reset.
	// Counts (`facets`) say how many documents each value holds; none while searching
	// (`showCounts`). Within a kind one of the chosen must match; tags all of them.
	let {
		filters,
		lookup,
		facets,
		showCounts,
		onchange,
		shown = null,
		total = null,
		archive = [],
		footer = true
	}: {
		filters: Filters;
		lookup: Lookup;
		facets: Facets | null;
		showCounts: boolean;
		onchange: (filters: Filters) => void;
		/** How many documents the filters leave; null while unknown. */
		shown?: number | null;
		/** How many documents there are; null while unknown. */
		total?: number | null;
		/** The years of the whole archive with documents, which the axis of the period spans. */
		archive?: readonly number[];
		/** The count and the reset at the foot; a phone's sheet has its own. */
		footer?: boolean;
	} = $props();

	const id = $props.id();
	// The words of the search over every value; while they stand, its matches replace the rows.
	let query = $state('');
	let search = $state<FilterSearch | null>(null);

	/** The focus into the search over every value (the key F, once the page opened the bar). */
	export function focusSearch() {
		search?.focus();
	}
	// Counts only where they are known: not while searching, not without facets.
	const counting = $derived(showCounts && facets !== null);
	const size = $derived(phone.current ? 'md' : 'sm');

	function set(patch: Partial<Filters>) {
		onchange({ ...filters, ...patch });
	}

	function counts(list: readonly ValueCount[] | undefined): Map<string, number> {
		return new Map((list ?? []).flatMap((entry) => (entry.id ? [[entry.id, entry.count]] : [])));
	}
	const byCount = <T extends { count: number | null; label: string }>(a: T, b: T) =>
		(b.count ?? 0) - (a.count ?? 0) || a.label.localeCompare(b.label);

	const tagById = $derived(new Map(lookup.tags.map((tag) => [tag.id, tag])));
	const groupNames = (ids: readonly string[]) =>
		ids.map((tagId) => tagById.get(tagId)?.name ?? tagId).join(', ');

	/** The tags of `scope` as their chips (colour, icon), most first: every one but a closed tag
	 * (one chosen stays to take off), so that nothing moves; one without documents in the
	 * choice greyed (web/DESIGN.md, "Steady layout"). */
	function chips(
		scope: TagScope,
		counted: Map<string, number>,
		chosen: readonly string[]
	): ChipItem[] {
		return ofScope(lookup.tags, scope)
			.filter((tag) => !tag.closed || chosen.includes(tag.id))
			.map((tag) => {
				const count = counting ? (counted.get(tag.id) ?? 0) : null;
				return {
					id: tag.id,
					label: tag.name,
					title: pathLabel(tag),
					count,
					color: tag.color,
					icon: tag.icon,
					disabled: count === 0 && !chosen.includes(tag.id)
				};
			})
			.toSorted((a, b) => (counting ? byCount(a, b) : 0));
	}

	/** The contacts or types of the chosen groups (and those below them), or all of them. */
	function values<T extends { id: string; name: string; group_ids: string[] }>(
		entries: readonly T[],
		counted: Map<string, number>,
		groups: readonly string[],
		avatar: (entry: T) => FilterValue['avatar']
	): FilterValue[] {
		const within =
			groups.length > 0
				? new Set(groups.flatMap((tagId) => [tagId, ...below(lookup.tags, tagId)]))
				: null;
		return entries
			.filter((entry) => within === null || entry.group_ids.some((tagId) => within.has(tagId)))
			.map((entry) => ({
				id: entry.id,
				label: entry.name,
				count: counting ? (counted.get(entry.id) ?? 0) : null,
				avatar: avatar(entry),
				hint: within === null ? groupNames(entry.group_ids) : undefined
			}));
	}

	const contactGroups = $derived(
		chips('contact', counts(facets?.contact_groups), filters.contactGroups)
	);
	const typeGroups = $derived(
		chips('document_type', counts(facets?.document_type_groups), filters.typeGroups)
	);
	const topics = $derived(chips('topic', counts(facets?.topics), filters.topics));
	const tags = $derived(chips('document', counts(facets?.tags), filters.tags));
	const contacts = $derived(
		values(lookup.contacts, counts(facets?.contacts), filters.contactGroups, (contact) => ({
			contact
		}))
	);
	const types = $derived(
		values(lookup.documentTypes, counts(facets?.document_types), filters.typeGroups, (type) => ({
			icon: type.icon ?? null
		}))
	);
	const spaces = $derived(
		lookup.spaces.map((space) => ({
			id: space.id,
			label: spaceLabel(space, lookup.users, session.user?.id),
			count: null
		}))
	);
	const fields = $derived([
		{ value: '', label: m.filter_field() },
		...lookup.fields.map((field) => ({ value: field.id, label: field.name }))
	]);

	// A date or period field: the filter takes a period its value lies in (`field_from`,
	// `field_to`).
	const datedField = $derived(
		lookup.fields.find(
			(field) =>
				field.id === filters.field && (field.data_type === 'date' || field.data_type === 'period')
		) ?? null
	);

	// What is chosen, as the chips each row shows.
	const chosen = $derived(filterChips(filters, lookup));
	const period = $derived(chosen.find((chip) => chip.kind === 'period') ?? null);

	const TITLES: Record<Kind, () => string> = {
		contact: m.facet_contact,
		type: m.facet_type,
		topic: m.facet_topic,
		tags: m.facet_tags,
		more: m.facet_further
	};
	// The filters without any value of a kind: "Auswahl leeren" of its dialog.
	const CLEARED: Record<Kind, (filters: Filters) => Filters> = {
		contact: (filters) => ({ ...filters, contacts: [], contactGroups: [] }),
		type: (filters) => ({ ...filters, types: [], typeGroups: [] }),
		topic: (filters) => ({ ...filters, topics: [] }),
		tags: (filters) => ({ ...filters, tags: [] }),
		more: (filters) => ({ ...withField(filters, null), spaces: [], facts: [] })
	};
	// A row for each kind there is something of; the rest always (facts).
	const rows = $derived(
		(
			[
				['contact', lookup.contacts.length + contactGroups.length > 0],
				['type', lookup.documentTypes.length + typeGroups.length > 0],
				['topic', topics.length > 0],
				['tags', tags.length > 0],
				['more', true]
			] as const
		)
			.filter(([, there]) => there)
			.map(([kind]) => ({
				kind,
				title: TITLES[kind](),
				chips: chosen.filter((chip) => chip.kind === kind)
			}))
	);
	// What the rest holds, while nothing of it is chosen.
	const furtherHint = $derived(
		[
			spaces.length > 1 ? m.facet_spaces() : null,
			lookup.fields.length > 0 ? m.facet_hint_field() : null,
			m.facet_facts()
		]
			.filter((hint) => hint !== null)
			.join(', ')
	);

	// "Häufig in dieser Auswahl": the most frequent values that narrow the choice further, of
	// the kinds where nothing is chosen yet (one of the chosen must match there, a second one
	// would widen it) and of the tags (all must match); two of each, the four with most.
	interface Suggestion {
		key: string;
		count: number;
		label: string;
		take: Partial<Filters>;
		contact?: (typeof lookup.contacts)[number];
		icon?: string | null;
		tag?: (typeof lookup.tags)[number];
		look?: 'topic' | 'tag';
	}
	const suggestions = $derived.by((): Suggestion[] => {
		if (!counting || !facets) return [];
		const total = facets.total;
		const narrows = (count: number | null | undefined) =>
			count !== null && count !== undefined && count > 0 && count < total;
		const top = <T extends { count: number }>(entries: T[], limit: number) =>
			entries
				.filter((entry) => narrows(entry.count))
				.toSorted((a, b) => b.count - a.count)
				.slice(0, limit);
		const found: Suggestion[] = [];
		if (filters.contacts.length === 0) {
			found.push(
				...top(
					contacts.map((value) => ({ ...value, count: value.count ?? 0 })),
					2
				).map((value) => ({
					key: `contact:${value.id}`,
					count: value.count,
					label: value.label,
					take: { contacts: [value.id] },
					contact: lookup.contacts.find((entry) => entry.id === value.id)
				}))
			);
		}
		if (filters.types.length === 0) {
			found.push(
				...top(
					types.map((value) => ({ ...value, count: value.count ?? 0 })),
					2
				).map((value) => ({
					key: `type:${value.id}`,
					count: value.count,
					label: value.label,
					take: { types: [value.id] },
					icon: 'icon' in value.avatar ? value.avatar.icon : null
				}))
			);
		}
		if (filters.topics.length === 0) {
			found.push(
				...top(
					topics.map((chip) => ({ ...chip, count: chip.count ?? 0 })),
					1
				).map((chip) => ({
					key: `topic:${chip.id}`,
					count: chip.count,
					label: chip.label,
					take: { topics: [chip.id] },
					tag: tagById.get(chip.id),
					look: 'topic' as const
				}))
			);
		}
		found.push(
			...top(
				tags
					.filter((chip) => !filters.tags.includes(chip.id))
					.map((chip) => ({ ...chip, count: chip.count ?? 0 })),
				2
			).map((chip) => ({
				key: `tag:${chip.id}`,
				count: chip.count,
				label: chip.label,
				take: { tags: [...filters.tags, chip.id] },
				tag: tagById.get(chip.id),
				look: 'tag' as const
			}))
		);
		return found.toSorted((a, b) => b.count - a.count).slice(0, 4);
	});

	let dialogOpen = $state(false);
	let kind = $state<Kind>('contact');
	// The places of the chips in the dialog: most first as the counts stood when it opened, kept
	// while it is open, so that a choice, which changes the counts, moves none of them (web/DESIGN.md,
	// "Chips": a value without documents "stays where it stands").
	let places = $state.raw(new Map<string, number>());
	function openKind(next: Kind) {
		places = new Map(
			[...contactGroups, ...typeGroups, ...topics, ...tags].map((chip, index) => [chip.id, index])
		);
		kind = next;
		dialogOpen = true;
	}
	/** `items` in their places of the open dialog; one that came since stands at the end. */
	function placed(items: ChipItem[]): ChipItem[] {
		const place = (item: ChipItem) => places.get(item.id) ?? places.size;
		return items.toSorted((a, b) => place(a) - place(b));
	}
	const kindChosen = $derived(chosen.some((chip) => chip.kind === kind));

	// "123 von 12.345 Dokumenten" while something is filtered, else how many there are; none
	// while searching by words, as in the dialog (the count of a search is an estimate).
	const countLine = $derived(
		!showCounts || shown === null
			? null
			: total === null || !isFiltered(filters)
				? m.documents_total({ count: formatNumber(shown) })
				: m.filters_shown_of({ shown: formatNumber(shown), total: formatNumber(total) })
	);
</script>

{#snippet chip(value: FilterChip)}
	{#if value.tag}
		<TagChip
			tag={value.tag}
			group={value.shape === 'outline'}
			topic={value.shape === 'square'}
			{size}
			onremove={() => set(value.without)}
			removeLabel={value.label}
		/>
	{:else}
		<Chip variant="selected" {size} onremove={() => set(value.without)} removeLabel={value.label}>
			{#snippet icon()}
				{#if value.contact}
					<ContactAvatar contact={value.contact} size="xs" class="-ml-1" />
				{:else if value.icon !== undefined}
					<TypeIcon icon={value.icon} class="size-3.5 shrink-0" />
				{/if}
			{/snippet}
			{value.name}
		</Chip>
	{/if}
{/snippet}

<Card.Root size="flush" class="overflow-hidden">
	<div class="px-3 pt-3 pb-1">
		<FilterSearch bind:this={search} {filters} {lookup} {facets} {counting} {onchange} bind:query />
	</div>
	{#if !query.trim()}
		<div
			class="flex flex-col gap-2.5 px-3.5 pt-2 pb-3.5"
			role="group"
			aria-labelledby="{id}-period"
		>
			<div class="flex min-h-6 items-center gap-2">
				<span id="{id}-period" class="flex-1 text-sm font-medium">{m.facet_period()}</span>
				{#if period}
					{@render chip(period)}
				{:else}
					<span class="text-sm text-muted-foreground">{m.facet_all_years()}</span>
				{/if}
			</div>
			<PeriodFacet
				years={facets?.years ?? []}
				{archive}
				undated={facets?.undated ?? 0}
				period={filters}
				showCounts={counting}
				onchange={(next) => set(next)}
			/>
		</div>

		{#each rows as row (row.kind)}
			<div
				class="flex min-h-12 items-center gap-2 border-t py-1.5 pr-1.5 pl-3.5"
				role="group"
				aria-labelledby="{id}-{row.kind}"
			>
				<span id="{id}-{row.kind}" class="w-24 shrink-0 text-sm font-medium">{row.title}</span>
				<div class="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 py-0.5 max-sm:gap-y-3">
					{#each row.chips as value (value.key)}
						{@render chip(value)}
					{:else}
						<span class="truncate text-sm text-muted-foreground">
							{row.kind === 'more' ? furtherHint : m.facet_all()}
						</span>
					{/each}
				</div>
				<IconButton
					variant="ghost"
					size="sm"
					label={m.facet_open({ kind: row.title })}
					aria-haspopup="dialog"
					onclick={() => openKind(row.kind)}
				>
					<ChevronRight aria-hidden="true" />
				</IconButton>
			</div>
		{/each}
		{#if suggestions.length > 0}
			<div
				class="flex flex-col gap-2 border-t px-3.5 pt-2.5 pb-3"
				role="group"
				aria-labelledby="{id}-often"
			>
				<span id="{id}-often" class="text-xs text-muted-foreground">{m.filter_suggestions()}</span>
				<div class="flex flex-wrap gap-1.5 max-sm:gap-y-3">
					{#each suggestions as suggestion (suggestion.key)}
						{#if suggestion.tag}
							<TagChip
								tag={suggestion.tag}
								topic={suggestion.look === 'topic'}
								{size}
								pressed={false}
								onclick={() => set(suggestion.take)}
							>
								{#snippet end()}
									<span class="shrink-0 tabular-nums opacity-70">
										{formatNumber(suggestion.count)}
									</span>
								{/snippet}
							</TagChip>
						{:else}
							<Chip {size} pressed={false} onclick={() => set(suggestion.take)}>
								{#snippet icon()}
									{#if suggestion.contact}
										<ContactAvatar contact={suggestion.contact} size="xs" class="-ml-1" />
									{:else}
										<TypeIcon
											icon={suggestion.icon}
											class="size-3.5 shrink-0 text-muted-foreground"
										/>
									{/if}
								{/snippet}
								{suggestion.label}
								<span class="tabular-nums opacity-70">
									{formatNumber(suggestion.count)}
								</span>
							</Chip>
						{/if}
					{/each}
				</div>
			</div>
		{/if}
	{/if}

	{#if footer}
		<div class="flex items-center gap-2 border-t bg-background py-1.5 pr-1.5 pl-3.5">
			<p
				class="min-w-0 flex-1 truncate text-xs text-muted-foreground tabular-nums"
				aria-live="polite"
			>
				{countLine}
			</p>
			<Button
				variant="ghost"
				size="sm"
				disabled={!isFiltered(filters)}
				onclick={() => onchange(NO_FILTERS)}
			>
				{m.filters_reset()}
			</Button>
		</div>
	{/if}
</Card.Root>

<FilterDialog
	bind:open={dialogOpen}
	title={TITLES[kind]()}
	count={counting ? (facets?.total ?? null) : null}
	onclear={kindChosen ? () => onchange(CLEARED[kind](filters)) : undefined}
>
	{#if kind === 'contact'}
		{#if contactGroups.length > 0}
			<div class="flex flex-col gap-1.5">
				<span class="text-xs text-muted-foreground" aria-hidden="true">
					{m.facet_contact_groups()}
				</span>
				<FacetChips
					look="group"
					label={m.facet_contact_groups()}
					items={placed(contactGroups)}
					selected={filters.contactGroups}
					onchange={(next) => set({ contactGroups: next })}
				/>
			</div>
		{/if}
		<FilterValues
			items={contacts}
			selected={filters.contacts}
			onchange={(next) => set({ contacts: next })}
			label={filters.contactGroups.length > 0
				? m.facet_contacts_in({ groups: groupNames(filters.contactGroups) })
				: m.facet_contacts()}
			searchLabel={m.facet_search_contacts()}
			folded={{
				count: (count) =>
					count === 1
						? m.facet_more_contacts_one()
						: m.facet_more_contacts({ count: formatNumber(count) }),
				hint: m.facet_folded_hint()
			}}
		/>
	{:else if kind === 'type'}
		{#if typeGroups.length > 0}
			<div class="flex flex-col gap-1.5">
				<span class="text-xs text-muted-foreground" aria-hidden="true">
					{m.facet_type_groups()}
				</span>
				<FacetChips
					look="group"
					label={m.facet_type_groups()}
					items={placed(typeGroups)}
					selected={filters.typeGroups}
					onchange={(next) => set({ typeGroups: next })}
				/>
			</div>
		{/if}
		<FilterValues
			items={types}
			selected={filters.types}
			onchange={(next) => set({ types: next })}
			label={filters.typeGroups.length > 0
				? m.facet_types_in({ groups: groupNames(filters.typeGroups) })
				: m.facet_types()}
			searchLabel={m.facet_search_types()}
			folded={{
				count: (count) =>
					count === 1
						? m.facet_more_types_one()
						: m.facet_more_types({ count: formatNumber(count) }),
				hint: m.facet_folded_hint()
			}}
		/>
	{:else if kind === 'topic'}
		<FacetChips
			look="topic"
			label={m.facet_topics()}
			items={placed(topics)}
			selected={filters.topics}
			onchange={(next) => set({ topics: next })}
		/>
	{:else if kind === 'tags'}
		<FacetChips
			look="tag"
			label={m.facet_tags()}
			items={placed(tags)}
			selected={filters.tags}
			onchange={(next) => set({ tags: next })}
		/>
	{:else}
		{#if spaces.length > 1}
			<FacetChips
				look="plain"
				label={m.facet_spaces()}
				items={spaces}
				selected={filters.spaces}
				onchange={(next) => set({ spaces: next })}
			/>
		{/if}
		{#if lookup.fields.length > 0}
			<Select
				aria-label={m.filter_field()}
				value={filters.field ?? ''}
				options={fields}
				onchange={(value) => onchange(withField(filters, value || null))}
				class="w-full"
			/>
			{#if datedField}
				<div class="flex flex-col gap-1.5" role="group" aria-labelledby="{id}-values">
					<span id="{id}-values" class="text-xs text-muted-foreground">
						{m.filter_field_values({ name: datedField.name })}
					</span>
					<PeriodInput
						label={datedField.name}
						value={{ start: filters.fieldFrom ?? '', end: filters.fieldTo ?? '' }}
						onchange={(values) => set(fieldValues(values.start, values.end))}
					/>
				</div>
			{/if}
		{/if}
		<div class="flex flex-col gap-1.5" role="group" aria-labelledby="{id}-facts">
			<span id="{id}-facts" class="text-xs text-muted-foreground">{m.facet_facts()}</span>
			<FactFilter
				facts={filters.facts}
				admin={session.isAdmin}
				onchange={(next) => set({ facts: next })}
			/>
		</div>
	{/if}
</FilterDialog>
