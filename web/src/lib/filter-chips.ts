/**
 * What the filters choose, each as the chip that lets it go (web/DESIGN.md, "Chips"): the chips
 * above the list (`ActiveFilters`) and the rows of the filter bar (`FilterPanel`) show the same.
 * Tags, topics and groups are their chips as everywhere (`tag`); a contact brings its logo, a
 * type its icon, a condition the icon of what it looks at. A value left out is its chip marked
 * "nicht", a kind a document may lack its empty chip ("ohne Kontakt").
 */
import ListTree from '@lucide/svelte/icons/list-tree';
import type { Component } from 'svelte';
import { factFilterLabel } from '#lib/facts.ts';
import { changeConditions, conditionsOfRef } from '#lib/filter-conditions.svelte.ts';
import { conditionParts, withoutCondition, type ConditionItem } from '#lib/filter-tree.ts';
import {
	cleared,
	FILTER_KINDS,
	FILTER_ROWS,
	ID_LISTS,
	LEFT_OUT,
	WITHOUT_ROWS,
	withField,
	withWithout,
	type ChosenList,
	type FilterKind,
	type Filters,
	type IdList,
	type Without
} from '#lib/filters.ts';
import { spaceLabel, type Contact, type Lookup, type Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { periodLabel } from '#lib/period-label.ts';
import { session } from '#lib/session.svelte.ts';
import { pathLabel } from '#lib/tags.ts';

export interface FilterChip {
	key: string;
	kind: FilterKind;
	name: string;
	/** What its ✕ says: "Filter „…“ entfernen". */
	label: string;
	/** Drawn outlined where it is no tag: a condition, a group that is not known. */
	outlined?: boolean;
	/** Chosen (`on`), left out (`not`: "nicht …"), or the documents that lack a kind (`none`:
	 * "ohne Kontakt"). */
	state: 'on' | 'not' | 'none';
	/** The filters without it. */
	without: Partial<Filters>;
	/** One item of the conditions: the rest of them is sealed as it goes (`dropChip`). */
	condition?: ConditionItem;
	/** A tag, topic or group: drawn as its chip. */
	tag?: Tag;
	/** A contact: its logo or initials before the name. */
	contact?: Contact;
	/** A document type: its icon before the name. */
	icon?: string | null;
	/** A condition: the icon of what it looks at. */
	symbol?: Component;
}

/** A lens as a condition names: its name. */
export type LensName = { id: string; name: string };

/** The list each list of ids belongs to: its own, or the one it leaves values out of. */
const CHOSEN_OF = Object.fromEntries(
	Object.entries(LEFT_OUT).flatMap(([chosen, left]) => [
		[chosen, chosen],
		[left, chosen]
	])
) as Record<IdList, ChosenList>;

/** The states of the row "Status" a document has or has not, in their order there. */
export const YES_NO_STATUSES = ['inbox', 'resubmission', 'expired'] as const;
export type YesNoStatus = (typeof YES_NO_STATUSES)[number];

/** A state of the row "Status" as its chip names it. */
export const STATUS_NAMES: Record<YesNoStatus | 'hidden', () => string> = {
	inbox: m.in_inbox,
	resubmission: m.status_resubmission,
	expired: m.status_expired,
	hidden: m.status_hidden
};

/** A kind a document may lack, as its chip names it: "Ohne Kontakt". */
export const WITHOUT_NAMES: Record<Without, () => string> = {
	contact: m.filter_without_contact,
	document_type: m.filter_without_type,
	topic: m.filter_without_topic,
	tags: m.filter_without_tags
};

/** Every value of the filters as its chip, in the order of the rows of the bar: period, contact
 * (groups first, those left out after the chosen, then "ohne"), type, topic, tags, space,
 * status, then the conditions (one chip each of a root of all). */
export function filterChips(
	filters: Filters,
	lookup: Lookup,
	lenses: readonly LensName[] = []
): FilterChip[] {
	const byId = new Map(lookup.tags.map((tag) => [tag.id, tag]));
	const tags = new Map(lookup.tags.map((tag) => [tag.id, pathLabel(tag)]));
	const contacts = new Map(lookup.contacts.map((contact) => [contact.id, contact]));
	const types = new Map(lookup.documentTypes.map((type) => [type.id, type]));
	const result: FilterChip[] = [];
	const period = periodLabel(filters);
	if (period) {
		result.push({
			key: 'period',
			kind: 'period',
			name: period,
			label: m.filter_remove({ name: period }),
			state: 'on',
			without: cleared(filters, 'period')
		});
	}
	// How each list of ids names its values, says what lets one go, and draws its chip.
	const lists: Record<
		ChosenList,
		{
			named: (id: string) => string | undefined;
			remove: (inputs: { name: string }) => string;
			outlined?: boolean;
		}
	> = {
		contactGroups: { named: (id) => tags.get(id), remove: m.filter_group_remove, outlined: true },
		contacts: {
			named: (id) => contacts.get(id)?.name,
			remove: m.filter_remove
		},
		typeGroups: { named: (id) => tags.get(id), remove: m.filter_group_remove, outlined: true },
		types: { named: (id) => types.get(id)?.name, remove: m.filter_remove },
		topics: { named: (id) => tags.get(id), remove: m.filter_topic_remove },
		tags: { named: (id) => tags.get(id), remove: m.filter_tag_remove },
		spaces: {
			named: (id) => {
				const space = lookup.spaces.find((entry) => entry.id === id);
				return space ? spaceLabel(space, lookup.users, session.user?.id) : undefined;
			},
			remove: m.filter_remove
		}
	};
	for (const key of ID_LISTS) {
		const chosen = CHOSEN_OF[key];
		const list = lists[chosen];
		const left = key !== chosen;
		for (const id of filters[key]) {
			const name = list.named(id) ?? id;
			result.push({
				key: `${key}:${id}`,
				kind: FILTER_KINDS[key].row,
				name,
				label: left ? m.filter_not_remove({ name }) : list.remove({ name }),
				outlined: list.outlined,
				state: left ? 'not' : 'on',
				without: { [key]: filters[key].filter((entry) => entry !== id) },
				tag:
					chosen === 'contacts' || chosen === 'types' || chosen === 'spaces'
						? undefined
						: byId.get(id),
				contact: chosen === 'contacts' ? contacts.get(id) : undefined,
				icon: chosen === 'types' ? (types.get(id)?.icon ?? null) : undefined
			});
		}
	}
	for (const kind of filters.without) {
		const name = WITHOUT_NAMES[kind]();
		result.push({
			key: `without:${kind}`,
			kind: WITHOUT_ROWS[kind],
			name,
			label: m.filter_remove({ name }),
			state: 'none',
			without: { without: withWithout(filters, kind, false).without }
		});
	}
	for (const status of YES_NO_STATUSES) {
		const value = filters[status];
		if (value === null) continue;
		const name = STATUS_NAMES[status]();
		result.push({
			key: status,
			kind: 'status',
			name,
			label: value ? m.filter_remove({ name }) : m.filter_not_remove({ name }),
			state: value ? 'on' : 'not',
			without: { [status]: null }
		});
	}
	// Left out by default: no chip then; only the hidden ones, or the hidden ones too.
	if (filters.hidden !== 'false') {
		const name = filters.hidden === 'true' ? m.status_hidden() : m.filter_hidden_too();
		result.push({
			key: 'hidden',
			kind: 'status',
			name,
			label: m.filter_remove({ name }),
			state: 'on',
			without: { hidden: 'false' }
		});
	}
	if (filters.conditions) result.push(...conditionChips(filters.conditions, lookup, lenses));
	if (filters.field) {
		const field = lookup.fields.find((entry) => entry.id === filters.field)?.name;
		const values = periodLabel({ dateFrom: filters.fieldFrom, dateTo: filters.fieldTo });
		// With a period of its values the field names itself ("Bezugszeitraum: September 2026").
		const name = values
			? `${field ?? filters.field}: ${values}`
			: `${m.filter_field()}: ${field ?? filters.field}`;
		result.push({
			key: 'field',
			kind: 'conditions',
			name,
			label: m.filter_remove({ name }),
			state: 'on',
			without: withField(filters, null)
		});
	}
	for (const fact of filters.facts) {
		const name = `${m.filter_fact()}: ${factFilterLabel(fact)}`;
		result.push({
			key: `fact:${fact}`,
			kind: 'conditions',
			name,
			label: m.filter_remove({ name }),
			state: 'on',
			without: { facts: filters.facts.filter((entry) => entry !== fact) }
		});
	}
	// In the order of the rows; within a row as they were added.
	return result.sort((a, b) => FILTER_ROWS.indexOf(a.kind) - FILTER_ROWS.indexOf(b.kind));
}

/** The chips of the conditions behind `ref`; one for all while they are not known (the API is
 * asked) or where they cannot be read. */
function conditionChips(ref: string, lookup: Lookup, lenses: readonly LensName[]): FilterChip[] {
	const conditions = conditionsOfRef(ref);
	if (!conditions) {
		const name =
			conditions === undefined ? m.filter_conditions_loading() : m.filter_conditions_unknown();
		return [
			{
				key: 'conditions',
				kind: 'conditions',
				name,
				label: m.filter_remove({ name }),
				outlined: true,
				state: 'on',
				without: { conditions: null },
				symbol: ListTree
			}
		];
	}
	const lensName = (id: string) =>
		lenses.find((lens) => lens.id === id)?.name ?? m.filter_lens_unknown();
	return conditionParts(conditions, lookup, lensName).map((part) => ({
		key: part.key,
		kind: 'conditions',
		name: part.name,
		label: m.filter_remove({ name: part.name }),
		outlined: true,
		state: 'on',
		without: { conditions: null },
		condition: part.item,
		symbol: part.icon
	}));
}

/** Lets `chip` go: `take` brings the filters without it to the page (done once they hold them).
 * One of several conditions goes once the rest of them is sealed, in its turn
 * (`changeConditions`, which `filters` tells by null that their page has gone); throws where the
 * API refuses the rest. */
export async function dropChip(
	{ condition, without }: FilterChip,
	filters: () => Filters | null,
	take: (filters: Filters) => unknown
): Promise<void> {
	if (condition !== undefined) {
		await changeConditions(filters, (held) => withoutCondition(held, condition), take);
		return;
	}
	const now = filters();
	if (now) await take({ ...now, ...without });
}
