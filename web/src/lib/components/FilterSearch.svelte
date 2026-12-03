<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import Layers from '@lucide/svelte/icons/layers';
	import type { components } from '#lib/api/schema.ts';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import LucideIcon from '#lib/components/LucideIcon.svelte';
	import TagChip, { chipLook } from '#lib/components/TagChip.svelte';
	import TypeAvatar from '#lib/components/TypeAvatar.svelte';
	import { periodOf, withField, yearPeriod, type Filters } from '#lib/filters.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import {
		spaceLabel,
		type Contact,
		type DocumentType,
		type Lookup,
		type Tag
	} from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { flipped } from '#lib/picking.ts';
	import { session } from '#lib/session.svelte.ts';
	import { ofScope, pathLabel } from '#lib/tags.ts';
	import { chipStyle } from '#lib/colors.ts';
	import { cn } from '#lib/utils.ts';

	type Facets = components['schemas']['DocumentFacetsOut'];
	type ValueCount = components['schemas']['ValueCount'];

	// One search over every value the filters know (web/DESIGN.md, "Filter bar"; Tobi,
	// 01.12.2026): years, contact groups, contacts, type groups, types, topics, tags, spaces and
	// fields. While words stand, the matches stand under the field by kind, each in its form
	// (a group, topic or tag its `TagChip`, a contact with its `ContactAvatar` and group, a type
	// with its `TypeAvatar`), the matched letters marked in the colour of their text, so that they
	// show on every chip; counts from the facets of the choice. A combobox: the arrows move
	// through the matches, Enter takes the marked one (the first at first), Escape clears the
	// words; a match taken toggles its value. The key F brings the focus here, as `/` does to the
	// search of the documents (not while one types).
	let {
		filters,
		lookup,
		facets,
		counting,
		onchange,
		query = $bindable('')
	}: {
		filters: Filters;
		lookup: Lookup;
		facets: Facets | null;
		counting: boolean;
		onchange: (filters: Filters) => void;
		query?: string;
	} = $props();

	type Match =
		| { kind: 'year'; year: number }
		| { kind: 'contactGroups' | 'typeGroups' | 'topics' | 'tags'; tag: Tag }
		| { kind: 'contacts'; contact: Contact }
		| { kind: 'types'; type: DocumentType }
		| { kind: 'spaces'; id: string }
		| { kind: 'field'; id: string };
	interface Found {
		key: string;
		label: string;
		count: number | null;
		chosen: boolean;
		match: Match;
		/** The marked letters: before, the match, after. */
		parts: [string, string, string];
	}

	const id = $props.id();
	let input = $state<HTMLInputElement | null>(null);
	let active = $state(0);

	const words = $derived(query.trim().toLocaleLowerCase());
	const tagById = $derived(new Map(lookup.tags.map((tag) => [tag.id, tag])));
	function counts(list: readonly ValueCount[] | undefined): Map<string, number> {
		return new Map((list ?? []).flatMap((entry) => (entry.id ? [[entry.id, entry.count]] : [])));
	}

	/** Where the words stand in `label`, or null where they do not. */
	function parts(label: string): [string, string, string] | null {
		const at = label.toLocaleLowerCase().indexOf(words);
		if (at < 0) return null;
		return [label.slice(0, at), label.slice(at, at + words.length), label.slice(at + words.length)];
	}

	const groups = $derived.by(() => {
		if (!words) return [];
		const chosenYear = (() => {
			const period = filters.period ? null : periodOf(filters);
			return period?.kind === 'year' ? period.year : null;
		})();
		const make = (
			kind: string,
			title: string,
			limit: number,
			entries: { key: string; label: string; count: number | null; chosen: boolean; match: Match }[]
		) => {
			const found = entries.flatMap((entry) => {
				const split = parts(entry.label);
				return split ? [{ ...entry, parts: split }] : [];
			});
			found.sort((a, b) => (b.count ?? -1) - (a.count ?? -1) || a.label.localeCompare(b.label));
			return { kind, title, found: found.slice(0, limit) as Found[] };
		};
		const tagged = (
			kind: 'contactGroups' | 'typeGroups' | 'topics' | 'tags',
			scope: Tag['scope'],
			counted: Map<string, number>
		) =>
			ofScope(lookup.tags, scope)
				.filter((tag) => !tag.closed || filters[kind].includes(tag.id))
				.map((tag) => ({
					key: `${kind}:${tag.id}`,
					label: tag.name,
					count: counting ? (counted.get(tag.id) ?? 0) : null,
					chosen: filters[kind].includes(tag.id),
					match: { kind, tag } as Match
				}));
		const yearCounts = new Map((facets?.years ?? []).map((year) => [year.year, year.count]));
		return [
			make(
				'year',
				m.facet_period(),
				3,
				[...yearCounts.keys()].map((year) => ({
					key: `year:${year}`,
					label: String(year),
					count: counting ? (yearCounts.get(year) ?? 0) : null,
					chosen: chosenYear === year,
					match: { kind: 'year', year }
				}))
			),
			make(
				'contactGroups',
				m.facet_contact_groups(),
				3,
				tagged('contactGroups', 'contact', counts(facets?.contact_groups))
			),
			make(
				'contacts',
				m.facet_contacts(),
				5,
				lookup.contacts.map((contact) => ({
					key: `contacts:${contact.id}`,
					label: contact.name,
					count: counting ? (counts(facets?.contacts).get(contact.id) ?? 0) : null,
					chosen: filters.contacts.includes(contact.id),
					match: { kind: 'contacts', contact }
				}))
			),
			make(
				'typeGroups',
				m.facet_type_groups(),
				3,
				tagged('typeGroups', 'document_type', counts(facets?.document_type_groups))
			),
			make(
				'types',
				m.facet_types(),
				3,
				lookup.documentTypes.map((type) => ({
					key: `types:${type.id}`,
					label: type.name,
					count: counting ? (counts(facets?.document_types).get(type.id) ?? 0) : null,
					chosen: filters.types.includes(type.id),
					match: { kind: 'types', type }
				}))
			),
			make('topics', m.facet_topics(), 3, tagged('topics', 'topic', counts(facets?.topics))),
			make('tags', m.facet_tags(), 3, tagged('tags', 'document', counts(facets?.tags))),
			make(
				'spaces',
				m.facet_spaces(),
				3,
				lookup.spaces.length > 1
					? lookup.spaces.map((space) => ({
							key: `spaces:${space.id}`,
							label: spaceLabel(space, lookup.users, session.user?.id),
							count: null,
							chosen: filters.spaces.includes(space.id),
							match: { kind: 'spaces', id: space.id }
						}))
					: []
			),
			make(
				'field',
				m.facet_fields(),
				3,
				lookup.fields.map((field) => ({
					key: `field:${field.id}`,
					label: field.name,
					count: null,
					chosen: filters.field === field.id,
					match: { kind: 'field', id: field.id }
				}))
			)
		].filter((group) => group.found.length > 0);
	});
	const all = $derived(groups.flatMap((group) => group.found));
	// A new search marks the first match again.
	$effect(() => {
		void words;
		active = 0;
	});
	const optionId = (index: number) => `${id}-option-${index}`;

	function take(found: Found) {
		const match = found.match;
		// A field goes with the period of its values (`withField`).
		const next =
			match.kind === 'field' ? withField(filters, found.chosen ? null : match.id) : { ...filters };
		if (match.kind === 'year') {
			Object.assign(
				next,
				found.chosen
					? { dateFrom: null, dateTo: null, period: null }
					: { ...yearPeriod(match.year), period: null }
			);
		} else if (match.kind === 'contacts') {
			next.contacts = flipped(filters.contacts, match.contact.id);
		} else if (match.kind === 'types') {
			next.types = flipped(filters.types, match.type.id);
		} else if (match.kind === 'spaces') {
			next.spaces = flipped(filters.spaces, match.id);
		} else if (match.kind !== 'field') {
			next[match.kind] = flipped(filters[match.kind], match.tag.id);
		}
		onchange(next);
		query = '';
		input?.focus();
	}

	function keydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && query) {
			event.preventDefault();
			event.stopPropagation();
			query = '';
		} else if (all.length === 0) {
			return;
		} else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			const by = event.key === 'ArrowDown' ? 1 : -1;
			active = (active + by + all.length) % all.length;
			document.getElementById(optionId(active))?.scrollIntoView({ block: 'nearest' });
		} else if (event.key === 'Enter') {
			event.preventDefault();
			take(all[active]);
		}
	}

	// F, not while typing: into the field.
	function shortcut(event: KeyboardEvent) {
		if (event.key.toLowerCase() !== 'f' || event.ctrlKey || event.metaKey || event.altKey) return;
		const target = event.target as HTMLElement | null;
		const typing =
			target !== null &&
			(target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));
		if (typing || !input || !shown(input)) return;
		event.preventDefault();
		input.focus();
	}

	/** Whether the element is drawn: neither it nor what it stands in is taken out. */
	function shown(element: Element): boolean {
		for (let at: Element | null = element; at; at = at.parentElement) {
			if (getComputedStyle(at).display === 'none') return false;
		}
		return true;
	}
</script>

<svelte:window onkeydown={shortcut} />

<div class="flex flex-col gap-2">
	<SearchField
		bind:ref={input}
		bind:value={query}
		label={m.filter_search()}
		size={phone.current ? 'md' : 'sm'}
		role="combobox"
		aria-expanded={words !== ''}
		aria-controls="{id}-list"
		aria-autocomplete="list"
		aria-activedescendant={all.length > 0 ? optionId(active) : undefined}
		onkeydown={keydown}
	>
		{#snippet end()}
			{#if !phone.current}
				<kbd
					class="rounded-md border bg-card px-1.5 font-mono text-micro leading-5 text-muted-foreground"
					aria-hidden="true"
				>
					{m.filter_search_key()}
				</kbd>
			{/if}
		{/snippet}
	</SearchField>
	{#if words}
		<div
			id="{id}-list"
			role="listbox"
			aria-label={m.filter_search_results()}
			class="flex flex-col gap-1"
		>
			{#each groups as group (group.kind)}
				<div role="group" aria-labelledby="{id}-{group.kind}" class="flex flex-col">
					<span
						id="{id}-{group.kind}"
						class="px-2 pt-1.5 pb-0.5 text-xs font-medium tracking-wide text-muted-foreground uppercase"
					>
						{group.title}
					</span>
					{#each group.found as found (found.key)}
						{@const index = all.indexOf(found)}
						{@render option(found, index)}
					{/each}
				</div>
			{:else}
				<EmptyNote size="line" class="px-2">
					{m.filter_search_none({ words: query.trim() })}
				</EmptyNote>
			{/each}
		</div>
	{/if}
</div>

{#snippet marked(found: Found)}
	{found.parts[0]}<mark class="rounded-xs bg-current/18 font-semibold text-inherit">
		{found.parts[1]}
	</mark>{found.parts[2]}
{/snippet}

{#snippet option(found: Found, index: number)}
	{@const match = found.match}
	<!-- svelte-ignore a11y_click_events_have_key_events -->
	<div
		id={optionId(index)}
		role="option"
		aria-selected={index === active}
		tabindex="-1"
		class={[
			'flex min-h-9 cursor-pointer items-center gap-2 rounded-lg px-2 text-sm max-sm:min-h-12',
			index === active ? 'bg-secondary' : 'hover:bg-secondary',
			found.count === 0 && !found.chosen && 'text-muted-foreground'
		]}
		onclick={() => take(found)}
		onpointermove={() => (active = index)}
	>
		{#if match.kind === 'contactGroups' || match.kind === 'typeGroups' || match.kind === 'topics' || match.kind === 'tags'}
			{@const look =
				match.kind === 'contactGroups' || match.kind === 'typeGroups'
					? 'group'
					: match.kind === 'topics'
						? 'topic'
						: 'tag'}
			<span class="flex min-w-0 flex-1">
				<!-- The tag's chip, drawn here so that the marked letters stand in it. -->
				<span
					class={cn(chipLook(look, match.tag.color), 'h-6 px-2 text-xs')}
					style={chipStyle(match.tag.color)}
					title={pathLabel(match.tag)}
				>
					{#if match.tag.icon}<LucideIcon name={match.tag.icon} class="size-3" />{/if}
					<span class="truncate">{@render marked(found)}</span>
				</span>
			</span>
		{:else}
			{#if match.kind === 'contacts'}
				<ContactAvatar contact={match.contact} />
			{:else if match.kind === 'types'}
				<TypeAvatar icon={match.type.icon} class="size-6 [&_svg]:size-3.5" />
			{:else}
				<span
					class="grid size-6 shrink-0 place-items-center rounded-full bg-panel text-brand"
					aria-hidden="true"
				>
					{#if match.kind === 'year'}
						<CalendarDays class="size-3.5" />
					{:else if match.kind === 'spaces'}
						<Layers class="size-3.5" />
					{:else}
						<SlidersHorizontal class="size-3.5" />
					{/if}
				</span>
			{/if}
			<span class="min-w-0 flex-1 truncate">{@render marked(found)}</span>
			{#if match.kind === 'contacts' && match.contact.group_ids.length > 0}
				{@const group = tagById.get(match.contact.group_ids[0])}
				{#if group}
					<TagChip tag={group} group size="sm" />
				{/if}
			{/if}
		{/if}
		{#if found.chosen}
			<Check class="size-4 shrink-0 text-brand" aria-label={m.filter_search_chosen()} />
		{:else if found.count !== null}
			<span class="shrink-0 text-xs text-muted-foreground tabular-nums">
				{formatNumber(found.count)}
			</span>
		{/if}
	</div>
{/snippet}
