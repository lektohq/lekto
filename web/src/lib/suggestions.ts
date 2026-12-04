/**
 * "Häufig in dieser Auswahl" of the filter bar (web/DESIGN.md, "Filter bar"): the most frequent
 * values that narrow the choice further, the four with most of two contacts and two types (only
 * while none of their kind is chosen: one of the chosen must match there, a second one would
 * widen the choice), one topic (likewise) and two tags (all must match: any not chosen narrows).
 * A value narrows when it holds some of the documents of the choice, not all of them.
 */
import type { KindValue } from '#lib/filter-values.ts';
import type { Filters } from '#lib/filters.ts';
import type { Contact, DocumentType, Tag } from '#lib/masterdata.svelte.ts';

export interface Suggestion {
	key: string;
	count: number;
	label: string;
	/** What choosing it changes of the filters. */
	take: Partial<Filters>;
	/** A contact: its avatar before the name. */
	contact?: Contact;
	/** A type: its icon before the name. */
	icon?: string | null;
	/** A topic or tag: drawn as its chip. */
	tag?: Tag;
	look?: 'topic' | 'tag';
}

/** The values to suggest for `filters`, of a choice of `total` documents; the values of each
 * kind as the bar offers them (the contacts and types of the chosen groups), counted. */
export function suggestionsOf(
	filters: Filters,
	total: number,
	values: {
		contacts: readonly KindValue<Contact>[];
		types: readonly KindValue<DocumentType>[];
		topics: readonly KindValue<Tag>[];
		tags: readonly KindValue<Tag>[];
	}
): Suggestion[] {
	const top = <T>(list: readonly KindValue<T>[], limit: number) =>
		list
			.flatMap((value) =>
				value.count !== null && value.count > 0 && value.count < total
					? [{ ...value, count: value.count }]
					: []
			)
			.toSorted((a, b) => b.count - a.count)
			.slice(0, limit);
	const found: Suggestion[] = [];
	if (filters.contacts.length === 0) {
		for (const { id, label, count, value } of top(values.contacts, 2)) {
			found.push({ key: `contact:${id}`, count, label, take: { contacts: [id] }, contact: value });
		}
	}
	if (filters.types.length === 0) {
		for (const { id, label, count, value } of top(values.types, 2)) {
			found.push({
				key: `type:${id}`,
				count,
				label,
				take: { types: [id] },
				icon: value.icon ?? null
			});
		}
	}
	if (filters.topics.length === 0) {
		for (const { id, label, count, value } of top(values.topics, 1)) {
			found.push({
				key: `topic:${id}`,
				count,
				label,
				take: { topics: [id] },
				tag: value,
				look: 'topic'
			});
		}
	}
	const open = values.tags.filter((value) => !filters.tags.includes(value.id));
	for (const { id, label, count, value } of top(open, 2)) {
		found.push({
			key: `tag:${id}`,
			count,
			label,
			take: { tags: [...filters.tags, id] },
			tag: value,
			look: 'tag'
		});
	}
	return found.toSorted((a, b) => b.count - a.count).slice(0, 4);
}
