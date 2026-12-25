<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { components } from '#lib/api/schema.ts';
	import Chip from '#lib/components/Chip.svelte';
	import ChosenFilterChip from '#lib/components/ChosenFilterChip.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import FacetChips, { type ChipItem } from '#lib/components/FacetChips.svelte';
	import type FilterConditions from '#lib/components/FilterConditions.svelte';
	import FilterDialog from '#lib/components/FilterDialog.svelte';
	import FilterSearch from '#lib/components/FilterSearch.svelte';
	import FilterValues, { type FilterValue } from '#lib/components/FilterValues.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import PeriodFacet from '#lib/components/PeriodFacet.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import TypeIcon from '#lib/components/TypeIcon.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import {
		dropChip,
		filterChips,
		STATUS_NAMES,
		WITHOUT_NAMES,
		YES_NO_STATUSES,
		type YesNoStatus,
		type FilterChip,
		type LensName
	} from '#lib/filter-chips.ts';
	import { changesThrough, conditionsOfRef } from '#lib/filter-conditions.svelte.ts';
	import { valuesByKind, type KindValue } from '#lib/filter-values.ts';
	import { suggestionsOf } from '#lib/suggestions.ts';
	import { reportError } from '#lib/errors.ts';
	import {
		cleared,
		FILTER_ROWS,
		isFiltered,
		LEFT_OUT,
		NO_FILTERS,
		stepped,
		withWithout,
		type ChosenList,
		type FilterKind,
		type Filters,
		type Without,
		nextState,
		type ValueState
	} from '#lib/filters.ts';
	import { formatList, formatNumber } from '#lib/i18n.ts';
	import type { Lookup, Tag } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { below, pathLabel } from '#lib/tags.ts';

	type Facets = components['schemas']['DocumentFacetsOut'];
	type Kind = Exclude<FilterKind, 'period'>;

	// The filters of the documents (web/DESIGN.md, "Filter bar"), beside the list (or in a sheet
	// on a phone), as one card: a search over every value, the period, then a row for each kind
	// (contact, type, topic, tags, space, status, conditions) with what is chosen as chips that
	// let it go, and a "›" that opens every value of the kind in a dialog; at the foot how many
	// documents the filters leave of all and a reset. Counts (`facets`) say how many documents
	// each value holds; none while searching (`showCounts`). Within a kind one of the chosen must
	// match (tags all of them), none of those left out; "Ohne …" takes the documents that lack
	// the kind too. The conditions are those of the rules, on what no row has.
	let {
		filters,
		lookup,
		facets,
		showCounts,
		onchange,
		shown = null,
		total = null,
		archive = [],
		lenses = [],
		footer = true
	}: {
		filters: Filters;
		lookup: Lookup;
		facets: Facets | null;
		showCounts: boolean;
		/** Done once `filters` hold them. */
		onchange: (filters: Filters) => unknown;
		/** How many documents the filters leave; null while unknown. */
		shown?: number | null;
		/** How many documents there are; null while unknown. */
		total?: number | null;
		/** The years of the whole archive with documents, which the axis of the period spans. */
		archive?: readonly number[];
		/** The user's lenses, which a condition may name. */
		lenses?: readonly LensName[];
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
	/** A value of `list` one step on: chosen, left out, neither. */
	const step = (list: ChosenList, value: string) => set(stepped(filters, list, value));
	const here = stillHere();
	async function remove(chip: FilterChip) {
		const still = here();
		try {
			await dropChip(chip, () => (still() ? filters : null), onchange);
		} catch (error) {
			reportError(error);
		}
	}

	// The values of each kind, counted from the facets of the choice, most first: for the rows,
	// the dialogs and the search.
	const byKind = $derived(valuesByKind(lookup, facets, counting, filters, session.user?.id));
	const tagById = $derived(byKind.tagById);
	/** The names of groups as a list: those a value is in, or those of which one must match
	 * (`disjunction`: "Versorger oder Wasser"). */
	const groupNames = (ids: readonly string[], type?: Intl.ListFormatType) =>
		formatList(
			ids.map((tagId) => tagById.get(tagId)?.name ?? tagId),
			type
		);

	/** Tags as their chips (colour, icon): every one but a closed tag (one chosen or left out stays
	 * to take off), and nothing moves; one without documents in the choice greyed (web/DESIGN.md,
	 * "Steady layout"). */
	function chips(
		list: readonly KindValue<Tag>[],
		chosen: readonly string[],
		left: readonly string[]
	): ChipItem[] {
		return list.map(({ id, label, count, value: tag }) => ({
			id,
			label,
			tooltip: pathLabel(tag),
			count,
			color: tag.color,
			icon: tag.icon,
			disabled: count === 0 && !chosen.includes(id) && !left.includes(id)
		}));
	}

	/** The contacts or types of the chosen groups (and those below them), or all of them. */
	function inGroups<T extends { group_ids: string[] }>(
		list: readonly KindValue<T>[],
		groups: readonly string[]
	): KindValue<T>[] {
		if (groups.length === 0) return [...list];
		const within = new Set(groups.flatMap((tagId) => [tagId, ...below(lookup.tags, tagId)]));
		return list.filter(({ value }) => value.group_ids.some((tagId) => within.has(tagId)));
	}
	/** Contacts or types as the rows of their dialog; their groups below, unless a group is
	 * chosen. */
	function valueRows<T extends { group_ids: string[] }>(
		list: readonly KindValue<T>[],
		grouped: boolean,
		avatar: (entry: T) => FilterValue['avatar']
	): FilterValue[] {
		return list.map(({ id, label, count, value }) => ({
			id,
			label,
			count,
			avatar: avatar(value),
			hint: grouped ? undefined : groupNames(value.group_ids)
		}));
	}

	const contactGroups = $derived(
		chips(byKind.contactGroups, filters.contactGroups, filters.notContactGroups)
	);
	const typeGroups = $derived(chips(byKind.typeGroups, filters.typeGroups, filters.notTypeGroups));
	const topics = $derived(chips(byKind.topics, filters.topics, filters.notTopics));
	const tags = $derived(chips(byKind.tags, filters.tags, filters.notTags));
	const contactValues = $derived(inGroups(byKind.contacts, filters.contactGroups));
	const typeValues = $derived(inGroups(byKind.types, filters.typeGroups));
	const contacts = $derived(
		valueRows(contactValues, filters.contactGroups.length > 0, (contact) => ({ contact }))
	);
	const types = $derived(
		valueRows(typeValues, filters.typeGroups.length > 0, (type) => ({ icon: type.icon ?? null }))
	);
	const spaces = $derived(byKind.spaces.map(({ id, label }) => ({ id, label, count: null })));
	// The states of a document in the user's eyes: open in the inbox, with a resubmission,
	// expired, hidden. Each step goes chosen → left out → neither; the hidden ones stand left out
	// by default (`hidden` false), neither is either (`any`).
	type Status = YesNoStatus | 'hidden';
	const HIDDEN_HELD = { any: null, true: true, false: false } as const;
	const STATUSES: readonly Status[] = [...YES_NO_STATUSES, 'hidden'];
	const statuses = $derived(STATUSES.map((id) => ({ id, label: STATUS_NAMES[id](), count: null })));
	function statusOf(id: Status): ValueState {
		const held = id === 'hidden' ? HIDDEN_HELD[filters.hidden] : filters[id];
		if (held === null) return null;
		return held ? 'on' : 'not';
	}
	function stepStatus(id: string) {
		const status = id as Status;
		const next = nextState(statusOf(status));
		const held = next === null ? null : next === 'on';
		if (status !== 'hidden') set({ [status]: held });
		else set({ hidden: held === null ? 'any' : held ? 'true' : 'false' });
	}
	/** How many documents lack a contact or a type, from the facets; null where unknown. */
	function lacking(kind: Without): number | null {
		if (!counting || !facets) return null;
		const list =
			kind === 'contact'
				? facets.contacts
				: kind === 'document_type'
					? facets.document_types
					: null;
		return list ? (list.find((entry) => entry.id === null)?.count ?? 0) : null;
	}

	// What is chosen, as the chips each row shows.
	const chosen = $derived(filterChips(filters, lookup, lenses));
	const period = $derived(chosen.find((chip) => chip.kind === 'period') ?? null);

	const TITLES: Record<Kind, () => string> = {
		contact: m.facet_contact,
		type: m.facet_type,
		topic: m.facet_topic,
		tags: m.facet_tags,
		space: m.field_space,
		status: m.facet_status,
		conditions: m.facet_conditions
	};
	// A row for each kind there is something of (`valuesByKind`: spaces only from two on); the
	// status and the conditions always; a row with a chosen value stays.
	const there = $derived<Record<Kind, boolean>>({
		contact: lookup.contacts.length + contactGroups.length > 0,
		type: lookup.documentTypes.length + typeGroups.length > 0,
		topic: topics.length > 0,
		tags: tags.length > 0,
		space: spaces.length > 0,
		status: true,
		conditions: true
	});
	const rows = $derived(
		FILTER_ROWS.filter((kind): kind is Kind => kind !== 'period')
			.map((kind) => ({
				kind,
				title: TITLES[kind](),
				chips: chosen.filter((chip) => chip.kind === kind)
			}))
			.filter((row) => there[row.kind] || row.chips.length > 0)
	);

	// "Häufig in dieser Auswahl", while counts are known (`suggestionsOf`).
	const suggestions = $derived(
		counting && facets
			? suggestionsOf(filters, facets.total, {
					contacts: contactValues,
					types: typeValues,
					topics: byKind.topics,
					tags: byKind.tags
				})
			: []
	);

	let dialogOpen = $state(false);
	let kind = $state<Kind>('contact');
	// The dialog of the conditions starts from what the changes before it leave, once the API has
	// told it.
	let through = $state(false);
	const told = $derived(
		filters.conditions === null || conditionsOfRef(filters.conditions) !== undefined
	);
	let conditionsBody = $state<ReturnType<typeof FilterConditions>>();
	// The places of the chips in the dialog: most first as the counts stood when it opened, kept
	// while it is open; a choice, which changes the counts, moves none of them (web/DESIGN.md,
	// "Chips": a value without documents "stays where it stands").
	let places = $state.raw(new Map<string, number>());
	function openKind(next: Kind) {
		places = new Map(
			[...contactGroups, ...typeGroups, ...topics, ...tags].map((chip, index) => [chip.id, index])
		);
		kind = next;
		dialogOpen = true;
		through = false;
		void changesThrough().then(() => (through = true));
	}
	/** `items` in their places of the open dialog; one that came since stands at the end. */
	function placed(items: ChipItem[]): ChipItem[] {
		const place = (item: ChipItem) => places.get(item.id) ?? places.size;
		return items.toSorted((a, b) => place(a) - place(b));
	}
	// The dialogs of contacts and of types, one body (`groupsAndValues`).
	interface Grouped {
		groups: ChipItem[];
		groupKey: 'contactGroups' | 'typeGroups';
		groupsLabel: string;
		values: FilterValue[];
		valueKey: 'contacts' | 'types';
		/** The kind a document may lack. */
		lack: Without;
		/** The name of the rows: all of the kind, or those in the chosen groups. */
		label: string;
		searchLabel: string;
		/** What the folded rows are, by their count. */
		folded: (count: number) => string;
	}
	const GROUPED = $derived<Record<'contact' | 'type', Grouped>>({
		contact: {
			groups: contactGroups,
			groupKey: 'contactGroups',
			groupsLabel: m.facet_contact_groups(),
			values: contacts,
			valueKey: 'contacts',
			lack: 'contact',
			label:
				filters.contactGroups.length > 0
					? m.facet_contacts_in({ groups: groupNames(filters.contactGroups, 'disjunction') })
					: m.facet_contacts(),
			searchLabel: m.facet_search_contacts(),
			folded: (count) =>
				count === 1
					? m.facet_more_contacts_one()
					: m.facet_more_contacts({ count: formatNumber(count) })
		},
		type: {
			groups: typeGroups,
			groupKey: 'typeGroups',
			groupsLabel: m.facet_type_groups(),
			values: types,
			valueKey: 'types',
			lack: 'document_type',
			label:
				filters.typeGroups.length > 0
					? m.facet_types_in({ groups: groupNames(filters.typeGroups, 'disjunction') })
					: m.facet_types(),
			searchLabel: m.facet_search_types(),
			folded: (count) =>
				count === 1 ? m.facet_more_types_one() : m.facet_more_types({ count: formatNumber(count) })
		}
	});
	const kindChosen = $derived(chosen.some((chip) => chip.kind === kind));

	// "123 von 12.345 Dokumenten" while something is filtered, else how many there are; none
	// while searching by words, as in the dialog.
	const countLine = $derived(
		!showCounts || shown === null
			? null
			: total === null || !isFiltered(filters)
				? m.documents_total({ count: formatNumber(shown) })
				: m.filters_shown_of({ shown: formatNumber(shown), total: formatNumber(total) })
	);
</script>

<!-- "Ohne …": the documents that lack the kind too, as their chip in the row. -->
{#snippet lack(without: Without)}
	{@const on = filters.without.includes(without)}
	{@const count = lacking(without)}
	<div>
		<Chip
			{size}
			pressed={on}
			mark={on ? 'none' : undefined}
			onclick={() => onchange(withWithout(filters, without, !on))}
		>
			{WITHOUT_NAMES[without]()}{#if count !== null}<span class="ml-1 tabular-nums opacity-70">
					{formatNumber(count)}
				</span>{/if}
		</Chip>
	</div>
{/snippet}

<!-- The dialog of contacts and of types: the groups as chips, the values as rows; each value
     chosen, left out or neither. -->
{#snippet groupsAndValues(body: Grouped)}
	{#if body.groups.length > 0}
		<div class="flex flex-col gap-1.5">
			<span class="text-xs text-muted-foreground" aria-hidden="true">{body.groupsLabel}</span>
			<FacetChips
				look="group"
				label={body.groupsLabel}
				items={placed(body.groups)}
				selected={filters[body.groupKey]}
				excluded={filters[LEFT_OUT[body.groupKey]]}
				onstep={(value) => step(body.groupKey, value)}
			/>
		</div>
	{/if}
	<FilterValues
		items={body.values}
		selected={filters[body.valueKey]}
		excluded={filters[LEFT_OUT[body.valueKey]]}
		onstep={(value) => step(body.valueKey, value)}
		label={body.label}
		searchLabel={body.searchLabel}
		folded={{ count: body.folded, hint: m.facet_folded_hint() }}
	/>
	{@render lack(body.lack)}
{/snippet}

<Card.Root size="flush" class="overflow-hidden">
	<div class="px-3 pt-3 pb-1">
		<FilterSearch bind:this={search} {filters} values={byKind} {onchange} bind:query />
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
					<ChosenFilterChip chip={period} {size} onremove={() => set(period.without)} />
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
						<ChosenFilterChip chip={value} {size} onremove={() => void remove(value)} />
					{:else}
						<span class="truncate text-sm text-muted-foreground">
							{row.kind === 'conditions'
								? m.filter_conditions_hint()
								: row.kind === 'status'
									? m.facet_all_but_hidden()
									: m.facet_all()}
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
								look={suggestion.look === 'topic' ? 'topic' : 'tag'}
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
	onclear={kindChosen
		? () => {
				if (kind === 'conditions') conditionsBody?.clear();
				onchange(cleared(filters, kind));
			}
		: undefined}
>
	{#if kind === 'contact' || kind === 'type'}
		<!-- One body each: a dialog of types never keeps the search of the contacts. -->
		{#key kind}
			{@render groupsAndValues(GROUPED[kind])}
		{/key}
	{:else if kind === 'topic'}
		<FacetChips
			look="topic"
			label={m.facet_topics()}
			items={placed(topics)}
			selected={filters.topics}
			excluded={filters.notTopics}
			onstep={(value) => step('topics', value)}
		/>
		{@render lack('topic')}
	{:else if kind === 'tags'}
		<FacetChips
			look="tag"
			label={m.facet_tags()}
			items={placed(tags)}
			selected={filters.tags}
			excluded={filters.notTags}
			onstep={(value) => step('tags', value)}
		/>
		{@render lack('tags')}
	{:else if kind === 'space'}
		<FacetChips
			look="plain"
			label={m.facet_spaces()}
			items={spaces}
			selected={filters.spaces}
			excluded={filters.notSpaces}
			onstep={(value) => step('spaces', value)}
		/>
	{:else if kind === 'status'}
		<FacetChips
			look="plain"
			label={m.facet_status()}
			items={statuses}
			selected={STATUSES.filter((id) => statusOf(id) === 'on')}
			excluded={STATUSES.filter((id) => statusOf(id) === 'not')}
			onstep={stepStatus}
		/>
		<p class="text-sm text-muted-foreground">{m.filter_status_hint()}</p>
	{:else}
		<OnDemand load={() => import('#lib/components/FilterConditions.svelte')} wanted>
			{#snippet children(Conditions)}
				{#if through && told}
					<Conditions bind:this={conditionsBody} {filters} {lookup} {lenses} {onchange} />
				{:else}
					<Loading />
				{/if}
			{/snippet}
		</OnDemand>
	{/if}
</FilterDialog>
