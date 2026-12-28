import type { components } from '#lib/api/schema.ts';
import { stateOf, type ChosenList, type Filters } from '#lib/filters.ts';
import { listLocale } from '#lib/i18n.ts';
import {
	spaceLabel,
	type Contact,
	type DocumentType,
	type FieldDefinition,
	type Lookup,
	type Space,
	type Tag
} from '#lib/masterdata.svelte.ts';
import { ofScope } from '#lib/tags.ts';

type Facets = components['schemas']['DocumentFacetsOut'];
type ValueCount = components['schemas']['ValueCount'];

// The values of every kind of the filters (web/DESIGN.md, "Filter bar"), derived once from the
// master data and the facets of the choice for the bar's rows and dialogs (`FilterPanel`) and
// its search (`FilterSearch`), each kind in one order (`mostFirst`).

/** A value of a kind with how many documents of the choice hold it. */
export interface KindValue<T> {
	id: string;
	label: string;
	/** Null where nothing is counted: while searching by words, without facets, for spaces and
	 * fields. */
	count: number | null;
	value: T;
}

/** The values of each kind; a closed tag only while chosen or left out, the spaces only from
 * two. */
export interface ValuesByKind {
	years: KindValue<number>[];
	contactGroups: KindValue<Tag>[];
	contacts: KindValue<Contact>[];
	typeGroups: KindValue<Tag>[];
	types: KindValue<DocumentType>[];
	topics: KindValue<Tag>[];
	tags: KindValue<Tag>[];
	spaces: KindValue<Space>[];
	fields: KindValue<FieldDefinition>[];
	/** Every tag by its id, closed ones too: the groups of a contact or type. */
	tagById: ReadonlyMap<string, Tag>;
}

/** Most first, then by name in the user's language (`listLocale`); without counts by name. The
 * one order of the values wherever the filters show them. */
export function mostFirst(
	a: { count: number | null; label: string },
	b: { count: number | null; label: string }
): number {
	return (b.count ?? -1) - (a.count ?? -1) || a.label.localeCompare(b.label, listLocale());
}

function counts(list: readonly ValueCount[] | undefined): Map<string, number> {
	return new Map((list ?? []).flatMap((entry) => (entry.id ? [[entry.id, entry.count]] : [])));
}

/** The values of each kind for `filters`; counted from `facets` where `counting` (a value the
 * facets do not name holds none), each kind `mostFirst`. `me` is the user's id, for the names
 * of personal spaces. */
export function valuesByKind(
	lookup: Lookup,
	facets: Facets | null,
	counting: boolean,
	filters: Filters,
	me: string | undefined
): ValuesByKind {
	const count = (counted: Map<string, number>, id: string) =>
		counting && facets ? (counted.get(id) ?? 0) : null;
	const sorted = <T>(values: KindValue<T>[]) => values.toSorted(mostFirst);
	const tagged = (kind: ChosenList, scope: Tag['scope'], list?: readonly ValueCount[]) => {
		const counted = counts(list);
		return sorted(
			ofScope(lookup.tags, scope)
				.filter((tag) => !tag.closed || stateOf(filters, kind, tag.id) !== null)
				.map((tag) => ({ id: tag.id, label: tag.name, count: count(counted, tag.id), value: tag }))
		);
	};
	const named = <T extends { id: string; name: string }>(
		entries: readonly T[],
		list: readonly ValueCount[] | undefined
	) => {
		const counted = counts(list);
		return sorted(
			entries.map((entry) => ({
				id: entry.id,
				label: entry.name,
				count: count(counted, entry.id),
				value: entry
			}))
		);
	};
	return {
		years: sorted(
			(facets?.years ?? []).map((year) => ({
				id: String(year.year),
				label: String(year.year),
				count: counting ? year.count : null,
				value: year.year
			}))
		),
		contactGroups: tagged('contactGroups', 'contact', facets?.contact_groups),
		contacts: named(lookup.contacts, facets?.contacts),
		typeGroups: tagged('typeGroups', 'document_type', facets?.document_type_groups),
		types: named(lookup.documentTypes, facets?.document_types),
		topics: tagged('topics', 'topic', facets?.topics),
		tags: tagged('tags', 'document', facets?.tags),
		spaces:
			lookup.spaces.length > 1
				? sorted(
						lookup.spaces.map((space) => ({
							id: space.id,
							label: spaceLabel(space, lookup.users, me),
							count: null,
							value: space
						}))
					)
				: [],
		fields: sorted(
			lookup.fields.map((field) => ({ id: field.id, label: field.name, count: null, value: field }))
		),
		tagById: new Map(lookup.tags.map((tag) => [tag.id, tag]))
	};
}
