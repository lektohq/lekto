/**
 * What the document form holds of each field, and how it follows a document that changed while
 * the person typed: a field they left alone takes the new value, one they changed keeps theirs.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import type { components } from '#lib/api/schema.ts';
import { fieldId, fieldKey } from '#lib/check-fields.ts';
import { sameValue, toApi, toInput, type ApiValue, type InputValue } from '#lib/fields.ts';
import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
import { initialValue, type ReviewValue } from '#lib/review.ts';

type Document = components['schemas']['DocumentDetails'];
type Check = components['schemas']['FieldCheckOut'];

/** What the inputs hold, by the names of the fields in checks (`contact`, `field:<id>`). A field
 * Lekto computes has no input and stands in none. */
export interface Draft {
	title: string;
	document_date: string;
	contact: string;
	topic: string;
	document_type: string;
	tags: string[];
	/** The filing chosen while the space check waits: a space, `other` for "Another space" (then
	 * `other_space`), or empty for none yet. */
	space: string;
	other_space: string;
	[custom: `field:${string}`]: InputValue;
}

export type DraftKey = keyof Draft;

export const draftKeys = (draft: Draft): DraftKey[] => Object.keys(draft) as DraftKey[];

type Fields = readonly FieldDefinition[];

/** The stored state of `document` as the inputs hold it. */
export function storedDraft(document: Document, fields: Fields): Draft {
	return {
		title: document.title,
		document_date: document.document_date ?? '',
		contact: document.contact_id ?? '',
		topic: document.topic_id ?? '',
		document_type: document.document_type_id ?? '',
		tags: [...document.tag_ids],
		space: '',
		other_space: '',
		...Object.fromEntries(
			fields
				.filter((field) => field.assignment !== 'template')
				.map((field) => [fieldKey(field.id), toInput(field.data_type, document.fields[field.id])])
		)
	};
}

/** The topic a contact keeps: `topic` where it enables it, else none, as the API does. */
export function keptTopic(contacts: Lookup['contacts'], contact: string, topic: string): string {
	const enabled = contacts.find((entry) => entry.id === contact)?.topic_ids ?? [];
	return enabled.includes(topic) ? topic : '';
}

/**
 * What the form starts with: the stored state, and in the fields still to decide (`checks`) what
 * the document has or the check suggests. `space` is the filing chosen from the start.
 */
export function startDraft(
	document: Document,
	{ fields, contacts }: Pick<Lookup, 'fields' | 'contacts'>,
	checks: readonly Check[],
	space: string
): Draft {
	const start: Draft = { ...storedDraft(document, fields), space };
	for (const check of checks) {
		if (!(check.field in start)) continue;
		put(start, check.field as DraftKey, initialValue(check, document, fields));
		if (check.field === 'contact') start.topic = keptTopic(contacts, start.contact, start.topic);
	}
	return start;
}

/** Puts a value into the draft, in the form its input holds. */
export function put(draft: Draft, key: DraftKey, value: ReviewValue): void {
	(draft as unknown as Record<string, ReviewValue>)[key] = value;
}

/** What the draft holds in a field, in the form of the API; null for an empty one (no tags: an
 * empty list). */
export function draftValue(draft: Draft, key: string, fields: Fields): ApiValue | string[] | null {
	const held: ReviewValue | undefined = draft[key as DraftKey];
	if (held === undefined) return null;
	const id = fieldId(key);
	if (id === null) {
		if (typeof held === 'string') return held.trim() || null;
		return Array.isArray(held) ? [...held] : null;
	}
	const field = fields.find((entry) => entry.id === id);
	return field ? toApi(field.data_type, held as InputValue) : null;
}

/** Whether two drafts hold the same in a field, however it is written. */
export function sameIn(key: DraftKey, a: Draft, b: Draft, fields: Fields): boolean {
	const [left, right] = [draftValue(a, key, fields), draftValue(b, key, fields)];
	if (Array.isArray(left) && Array.isArray(right)) {
		return JSON.stringify([...left].sort()) === JSON.stringify([...right].sort());
	}
	return sameValue(left as ApiValue | null, right as ApiValue | null);
}
