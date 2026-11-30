/**
 * The groups of the inbox (web/DESIGN.md, "Inbox"; Tobi, 30.11.2026): what an open document
 * waits for, as `GET /inbox` lists them (`group`, in their order), their titles and looks, and
 * what an entry waits for in words, without the field its group names already.
 */
import type { components } from '#lib/api/schema.ts';
import { fieldLabel } from '#lib/describe.ts';
import type { InboxItem } from '#lib/inbox-view.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { labelled, reasonsText } from '#lib/reasons.ts';

export type InboxGroup = components['schemas']['InboxGroup'];

/** The words of a group's title. */
export const GROUP_TITLES: Record<InboxGroup, () => string> = {
	intervene: m.inbox_intervene,
	document_date: m.inbox_group_document_date,
	contact: m.inbox_group_contact,
	topic: m.inbox_group_topic,
	document_type: m.inbox_group_document_type,
	fields: m.inbox_group_fields,
	space: m.inbox_group_space,
	title: m.inbox_group_title,
	review: m.inbox_group_review,
	other: m.inbox_group_other,
	processing: m.inbox_processing,
	new: m.inbox_new
};

/** How a group's title looks (`GroupTitle`'s tone, which gives its mark too): red, new,
 * processing, else the yellow of a question. */
export function groupTone(group: InboxGroup): 'intervene' | 'review' | 'new' | 'processing' {
	if (group === 'intervene' || group === 'new' || group === 'processing') return group;
	return 'review';
}

/** The question a check's field asks, as the API groups it (`domain.inbox.question_of`): a
 * custom field the fields; one no group names (the tags of an import) other. */
export function questionOf(field: string): InboxGroup {
	if (field.startsWith('field:')) return 'fields';
	switch (field) {
		case 'document_date':
		case 'contact':
		case 'topic':
		case 'document_type':
		case 'space':
		case 'title':
		case 'review':
			return field;
		default:
			return 'other';
	}
}

/** The entries of `items` that name a document for the first time: the Beam and the stepper
 * go through each document once, where the inbox lists one in several groups. `seen`: the
 * documents named before (on the pages loaded so far); those of `items` are added to it. */
export function firstEntries(items: readonly InboxItem[], seen = new Set<string>()): InboxItem[] {
	return items.filter((item) => {
		if (seen.has(item.document.id)) return false;
		seen.add(item.document.id);
		return true;
	});
}

/** The documents of `items`, each once, in the order of the list. */
export function documentsOnce(items: readonly InboxItem[]): string[] {
	return firstEntries(items).map((item) => item.document.id);
}

/** Consecutive entries of one group, as the API lists them. */
export interface Section {
	group: InboxGroup | null;
	items: InboxItem[];
}

/** The entries by group, in the order the API lists them (by group); one section without a
 * group where the list is not grouped (done). */
export function sections(items: readonly InboxItem[]): Section[] {
	const found: Section[] = [];
	for (const item of items) {
		const last = found.at(-1);
		if (last && last.group === item.group) last.items.push(item);
		else found.push({ group: item.group, items: [item] });
	}
	return found;
}

/**
 * What the entry waits for in its group, in words: for a question the reasons of its checks,
 * without the field the group's title names (each field by its name under the fields); for
 * red, other and an entry without such checks the reasons of the first open node (under
 * other the first that names no field). Null where nothing tells.
 */
export function waitsFor(item: InboxItem, lookup: Lookup | null): string | null {
	const group = item.group;
	// A question that names its fields: every yellow group but other.
	if (group && group !== 'other' && groupTone(group) === 'review') {
		const texts = item.open
			.flatMap((node) => node.fields)
			.filter((check) => questionOf(check.field) === group)
			.map((check) => {
				const text = reasonsText(check.reasons, check.reason);
				if (!text) return null;
				if (group === 'fields')
					return m.reason_field({ field: fieldLabel(check.field, lookup), text });
				return upperFirst(text);
			})
			.filter((text) => text !== null);
		if (texts.length > 0) return [...new Set(texts)].join('; ');
	}
	const node =
		group === 'other'
			? (item.open.find((entry) => entry.fields.length === 0) ?? item.open[0])
			: item.open[0];
	return reasonsText(node?.reasons, node?.reason, labelled(lookup));
}

/** A reason standing alone starts as a sentence. */
function upperFirst(text: string): string {
	return text.charAt(0).toLocaleUpperCase() + text.slice(1);
}
