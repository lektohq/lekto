<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import Check from '@lucide/svelte/icons/check';
	import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import Layers from '@lucide/svelte/icons/layers';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import { keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import SearchField from '#lib/components/SearchField.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import TypeAvatar from '#lib/components/TypeAvatar.svelte';
	import { reportError } from '#lib/errors.ts';
	import { changeConditions, conditionsOfRef } from '#lib/filter-conditions.svelte.ts';
	import {
		fieldPresent,
		holdsCondition,
		withCondition,
		withoutCondition
	} from '#lib/filter-tree.ts';
	import {
		cleared,
		periodOf,
		stateOf,
		withField,
		yearPeriod,
		type Filters,
		withState
	} from '#lib/filters.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { isShortcut, isShown } from '#lib/key-shortcut.ts';
	import type { KindValue, ValuesByKind } from '#lib/filter-values.ts';
	import type { Contact, DocumentType, Tag } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { lookOf } from '#lib/tag-scopes.ts';
	import { coarsePointer } from '#lib/touch.svelte.ts';
	import { markedWords, matchesWords, searchWords, type MarkedPart } from '#lib/picking.ts';

	// One search over every value the filters know (web/DESIGN.md, "Filter bar"): years, contact
	// groups, contacts, type groups, types, topics, tags, spaces and fields. While words stand, the
	// matches stand under the field by kind, each in its form (a group, topic or tag its `TagChip`,
	// a contact with its `ContactAvatar` and group, a type with its `TypeAvatar`), the matched
	// letters marked in the colour of their text, which shows on every chip; counts from the
	// facets of the choice. A combobox: the arrows move through the matches, Enter takes the marked
	// one (the first at first), Escape clears the words; a match taken toggles its value (one left
	// out it lets go; a field is a condition: the field has a value). The key F
	// brings the focus here, as `/` does to the search of the documents (not while one types).
	let {
		filters,
		values,
		onchange,
		query = $bindable('')
	}: {
		filters: Filters;
		/** The values of each kind, counted from the facets of the choice (`valuesByKind`). */
		values: ValuesByKind;
		/** Done once `filters` hold them. */
		onchange: (filters: Filters) => unknown;
		query?: string;
	} = $props();

	// A year, a field, or a value of a list of ids (`IdList`), which a match taken toggles.
	type Match =
		| { kind: 'year'; year: number }
		| { kind: 'field'; id: string }
		| { kind: 'contactGroups' | 'typeGroups' | 'topics' | 'tags'; id: string; tag: Tag }
		| { kind: 'contacts'; id: string; contact: Contact }
		| { kind: 'types'; id: string; type: DocumentType }
		| { kind: 'spaces'; id: string };
	interface Found {
		key: string;
		label: string;
		count: number | null;
		chosen: boolean;
		match: Match;
		/** The name in parts, the words of the search marked. */
		parts: MarkedPart[];
	}

	const id = $props.id();
	let input = $state<HTMLInputElement | null>(null);
	let active = $state(0);

	// The words of the search, each somewhere in a name, in any order, as every search of the
	// browser takes them (`picking.ts`).
	const words = $derived(searchWords(query));

	/** `label` with the words marked, or null where not every word stands in it. */
	function parts(label: string): MarkedPart[] | null {
		return matchesWords(label, words) ? markedWords(label, words) : null;
	}

	// The conditions of the filters, where a field's match may stand; undefined while the API has
	// not told them: a field taken then waits (`told`), so that it replaces none of them.
	const conditions = $derived(filters.conditions ? conditionsOfRef(filters.conditions) : null);
	const waiting: (() => void)[] = [];
	const told = () =>
		conditions === undefined
			? new Promise<void>((resolve) => waiting.push(resolve))
			: Promise.resolve();
	$effect(() => {
		if (conditions !== undefined) for (const goOn of waiting.splice(0)) goOn();
	});

	const groups = $derived.by(() => {
		if (!words) return [];
		const chosenYear = (() => {
			const period = filters.period ? null : periodOf(filters);
			return period?.kind === 'year' ? period.year : null;
		})();
		// The values come most first (`valuesByKind`); the matches keep their order.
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
			return { kind, title, found: found.slice(0, limit) as Found[] };
		};
		const tagged = (
			kind: 'contactGroups' | 'typeGroups' | 'topics' | 'tags',
			list: readonly KindValue<Tag>[]
		) =>
			list.map((value) => ({
				key: `${kind}:${value.id}`,
				label: value.label,
				count: value.count,
				chosen: stateOf(filters, kind, value.id) !== null,
				match: { kind, id: value.id, tag: value.value } as Match
			}));
		return [
			make(
				'year',
				m.facet_period(),
				3,
				values.years.map((value) => ({
					key: `year:${value.id}`,
					label: value.label,
					count: value.count,
					chosen: chosenYear === value.value,
					match: { kind: 'year', year: value.value }
				}))
			),
			make(
				'contactGroups',
				m.facet_contact_groups(),
				3,
				tagged('contactGroups', values.contactGroups)
			),
			make(
				'contacts',
				m.facet_contacts(),
				5,
				values.contacts.map((value) => ({
					key: `contacts:${value.id}`,
					label: value.label,
					count: value.count,
					chosen: stateOf(filters, 'contacts', value.id) !== null,
					match: { kind: 'contacts', id: value.id, contact: value.value }
				}))
			),
			make('typeGroups', m.facet_type_groups(), 3, tagged('typeGroups', values.typeGroups)),
			make(
				'types',
				m.facet_types(),
				3,
				values.types.map((value) => ({
					key: `types:${value.id}`,
					label: value.label,
					count: value.count,
					chosen: stateOf(filters, 'types', value.id) !== null,
					match: { kind: 'types', id: value.id, type: value.value }
				}))
			),
			make('topics', m.facet_topics(), 3, tagged('topics', values.topics)),
			make('tags', m.facet_tags(), 3, tagged('tags', values.tags)),
			make(
				'spaces',
				m.facet_spaces(),
				3,
				values.spaces.map((value) => ({
					key: `spaces:${value.id}`,
					label: value.label,
					count: null,
					chosen: stateOf(filters, 'spaces', value.id) !== null,
					match: { kind: 'spaces', id: value.id }
				}))
			),
			make(
				'field',
				m.facet_fields(),
				3,
				values.fields.map((value) => ({
					key: `field:${value.id}`,
					label: value.label,
					count: null,
					chosen:
						filters.field === value.id ||
						holdsCondition(conditions ?? null, fieldPresent(value.id)),
					match: { kind: 'field', id: value.id }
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

	/** The filters with a year or a value of a list taken, or let go; without the field of an
	 * older address, which goes with the period of its values (`withField`). */
	function toggled(match: Match, chosen: boolean): Filters {
		if (match.kind === 'field') return withField(filters, null);
		if (match.kind === 'year') {
			return chosen
				? cleared(filters, 'period')
				: { ...filters, ...yearPeriod(match.year), period: null };
		}
		return { ...filters, ...withState(filters, match.kind, match.id, chosen ? null : 'on') };
	}

	const here = stillHere();
	/** Takes a match, or lets it go; a field is a condition: the words stand until it is sealed. */
	async function take({ match, chosen }: Found) {
		// Back into the field for the next words; not under a finger.
		if (!coarsePointer.current) input?.focus();
		if (match.kind === 'field' && filters.field !== match.id) {
			const condition = fieldPresent(match.id);
			const [asked, from, still] = [query, filters.conditions, here()];
			await told();
			if (!still() || filters.conditions !== from) return; // a reset, a lens
			try {
				await changeConditions(
					() => (still() ? filters : null),
					(held) => (chosen ? withoutCondition(held, condition) : withCondition(held, condition)),
					onchange
				);
			} catch (error) {
				reportError(error);
				return;
			}
			if (!still() || query !== asked) return; // the next words are typed already
		} else {
			onchange(toggled(match, chosen));
		}
		query = '';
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
			void take(all[active]);
		}
	}

	/** The focus into the field: the key F, and the documents page once it opened the bar. */
	export function focus() {
		input?.focus();
	}

	// F, where it would do nothing else (`isShortcut`): into the field.
	function shortcut(event: KeyboardEvent) {
		if (!isShortcut(event, SHORTCUTS.filters, input) || !isShown(input)) return;
		event.preventDefault();
		focus();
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
		aria-keyshortcuts={keyshortcuts(SHORTCUTS.filters)}
		aria-activedescendant={all.length > 0 ? optionId(active) : undefined}
		onkeydown={keydown}
	>
		{#snippet end()}
			{#if !phone.current}
				<ShortcutKeys shortcut={SHORTCUTS.filters} />
			{/if}
		{/snippet}
	</SearchField>
	{#if words}
		<div>
			<div
				id="{id}-list"
				role="listbox"
				aria-label={m.filter_search_results()}
				class="flex flex-col gap-1"
			>
				{#each groups as group (group.kind)}
					<div role="group" aria-labelledby="{id}-{group.kind}" class="flex flex-col">
						<Eyebrow as="span" id="{id}-{group.kind}" class="px-2 pt-1.5 pb-0.5">
							{group.title}
						</Eyebrow>
						{#each group.found as found (found.key)}
							{@const index = all.indexOf(found)}
							{@render option(found, index)}
						{/each}
					</div>
				{/each}
			</div>
			<!-- Outside the list, which holds options only; said when it comes. -->
			<div role="status">
				{#if groups.length === 0}
					<EmptyNote size="line" class="px-2">
						{m.filter_search_none({ words: query.trim() })}
					</EmptyNote>
				{/if}
			</div>
		</div>
	{/if}
</div>

{#snippet marked(found: Found)}
	{#each found.parts as part, index (index)}{#if part.marked}<mark
				class="rounded-xs bg-current/15 font-semibold text-inherit"
			>
				{part.text}
			</mark>{:else}{part.text}{/if}{/each}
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
		onclick={() => void take(found)}
		onpointermove={() => (active = index)}
	>
		{#if match.kind === 'contactGroups' || match.kind === 'typeGroups' || match.kind === 'topics' || match.kind === 'tags'}
			<span class="flex min-w-0 flex-1">
				<TagChip tag={match.tag} look={lookOf(match.tag.scope)} size="sm">
					{#snippet name()}{@render marked(found)}{/snippet}
				</TagChip>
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
				{@const group = values.tagById.get(match.contact.group_ids[0])}
				{#if group}
					<TagChip tag={group} look="group" size="sm" />
				{/if}
			{/if}
		{/if}
		{#if found.chosen}
			<Check class="size-4 shrink-0 text-brand" aria-hidden="true" />
			<span class="sr-only">{m.filter_search_chosen()}</span>
		{:else if found.count !== null}
			<span class="shrink-0 text-xs text-muted-foreground tabular-nums">
				{formatNumber(found.count)}
			</span>
		{/if}
	</div>
{/snippet}
