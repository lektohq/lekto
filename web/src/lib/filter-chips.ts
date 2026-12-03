/**
 * What the filters choose, each as the chip that lets it go (web/DESIGN.md, "Chips"): the chips
 * above the list (`ActiveFilters`) and the rows of the filter bar (`FilterPanel`) show the same.
 * Tags, topics and groups are their chips as everywhere (`tag`); a contact brings its logo, a
 * type its icon.
 */
import { factFilterLabel } from '#lib/facts.ts';
import type { Filters } from '#lib/filters.ts';
import { spaceLabel, type Contact, type Lookup, type Tag } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { periodLabel } from '#lib/period-label.ts';
import { session } from '#lib/session.svelte.ts';
import { pathLabel } from '#lib/tags.ts';

/** The row of the filter bar a chip stands in. */
export type FilterKind = 'period' | 'contact' | 'type' | 'topic' | 'tags' | 'more';

export interface FilterChip {
	key: string;
	kind: FilterKind;
	name: string;
	/** What its ✕ says: "Filter „…“ entfernen". */
	label: string;
	shape: 'round' | 'square' | 'outline';
	/** The filters without it. */
	without: Partial<Filters>;
	/** A tag, topic or group: drawn as its chip. */
	tag?: Tag;
	/** A contact: its logo or initials before the name. */
	contact?: Contact;
	/** A document type: its icon before the name. */
	icon?: string | null;
}

/** Every chosen value as its chip, in the order of the bar: period, contact (groups first),
 * type (groups first), topic, tags, then space, field and facts. */
export function filterChips(filters: Filters, lookup: Lookup): FilterChip[] {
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
			shape: 'round',
			without: { dateFrom: null, dateTo: null, period: null }
		});
	}
	const lists = [
		{
			key: 'contactGroups',
			kind: 'contact',
			named: (id: string) => tags.get(id),
			remove: m.filter_group_remove,
			shape: 'outline'
		},
		{
			key: 'contacts',
			kind: 'contact',
			named: (id: string) => contacts.get(id)?.name,
			remove: m.filter_remove,
			shape: 'round'
		},
		{
			key: 'typeGroups',
			kind: 'type',
			named: (id: string) => tags.get(id),
			remove: m.filter_group_remove,
			shape: 'outline'
		},
		{
			key: 'types',
			kind: 'type',
			named: (id: string) => types.get(id)?.name,
			remove: m.filter_remove,
			shape: 'round'
		},
		{
			key: 'topics',
			kind: 'topic',
			named: (id: string) => tags.get(id),
			remove: m.filter_topic_remove,
			shape: 'square'
		},
		{
			key: 'tags',
			kind: 'tags',
			named: (id: string) => tags.get(id),
			remove: m.filter_tag_remove,
			shape: 'round'
		},
		{
			key: 'spaces',
			kind: 'more',
			named: (id: string) => {
				const space = lookup.spaces.find((entry) => entry.id === id);
				return space ? spaceLabel(space, lookup.users, session.user?.id) : undefined;
			},
			remove: m.filter_remove,
			shape: 'round'
		}
	] as const;
	for (const list of lists) {
		for (const id of filters[list.key]) {
			const name = list.named(id) ?? id;
			const tagged = ['topics', 'tags', 'contactGroups', 'typeGroups'].includes(list.key);
			result.push({
				key: `${list.key}:${id}`,
				kind: list.kind,
				name,
				label: list.remove({ name }),
				shape: list.shape,
				without: { [list.key]: filters[list.key].filter((entry) => entry !== id) },
				tag: tagged ? byId.get(id) : undefined,
				contact: list.key === 'contacts' ? contacts.get(id) : undefined,
				icon: list.key === 'types' ? (types.get(id)?.icon ?? null) : undefined
			});
		}
	}
	if (filters.field) {
		const field = lookup.fields.find((entry) => entry.id === filters.field)?.name;
		const values = periodLabel({ dateFrom: filters.fieldFrom, dateTo: filters.fieldTo });
		// With a period of its values the field names itself ("Bezugszeitraum: September 2026").
		const name = values
			? `${field ?? filters.field}: ${values}`
			: `${m.filter_field()}: ${field ?? filters.field}`;
		result.push({
			key: 'field',
			kind: 'more',
			name,
			label: m.filter_remove({ name }),
			shape: 'round',
			without: { field: null, fieldFrom: null, fieldTo: null }
		});
	}
	for (const fact of filters.facts) {
		const name = `${m.filter_fact()}: ${factFilterLabel(fact)}`;
		result.push({
			key: `fact:${fact}`,
			kind: 'more',
			name,
			label: m.filter_remove({ name }),
			shape: 'round',
			without: { facts: filters.facts.filter((entry) => entry !== fact) }
		});
	}
	return result;
}
