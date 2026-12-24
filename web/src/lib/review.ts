/**
 * The decisions of a review: what each open field holds in the form. The confirmation itself
 * (`POST /documents/{id}/confirm`) is built by the document form.
 */
import type { components } from '#lib/api/schema.ts';
import { emptyValue, toInput, type ApiValue, type InputValue } from '#lib/fields.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';

type Document = components['schemas']['DocumentDetails'];
type Check = components['schemas']['FieldCheckOut'];

/** What a form field holds: text (ids, dates), a list of ids (tags) or a field value. */
export type ReviewValue = string | string[] | InputValue;

/** The basic fields a review decides, each with the property that holds it, in the document as in a
 * change of it (`DocumentPatch`). */
export const BASIC_FIELDS = {
	contact: 'contact_id',
	topic: 'topic_id',
	document_type: 'document_type_id',
	document_date: 'document_date',
	tags: 'tag_ids'
} as const satisfies Record<string, keyof Document & keyof components['schemas']['DocumentPatch']>;

export type BasicField = keyof typeof BASIC_FIELDS;

export function isBasicField(field: string): field is BasicField {
	return Object.hasOwn(BASIC_FIELDS, field);
}

/** What `document` holds in a basic field, in the form of the API. */
export function storedValue(
	document: Pick<Document, (typeof BASIC_FIELDS)[BasicField]>,
	field: BasicField
): string | string[] | null {
	return document[BASIC_FIELDS[field]] ?? null;
}

/** Fields of the rules that need no input of their own: confirming keeps their value. */
export const RULE_FIELDS = ['space', 'title', 'review'] as const;

export function isRuleField(field: string): boolean {
	return (RULE_FIELDS as readonly string[]).includes(field);
}

/** What a new version of the file reads where a person confirmed something else (the reason
 * `new_version_differs`): the field keeps the confirmed value, this is shown beside it. Null
 * for any other check. */
export function readAnew(check: Check): unknown {
	const differs = check.reasons?.some((reason) => reason.code === 'new_version_differs');
	return differs ? (check.suggestion ?? null) : null;
}

export function fieldId(field: string): string | null {
	return field.startsWith('field:') ? field.slice('field:'.length) : null;
}

/** The value a field starts with: what the document has, else the suggestion, else empty. */
export function initialValue(
	check: Check,
	document: Document,
	fields: readonly FieldDefinition[]
): ReviewValue {
	const id = fieldId(check.field);
	if (id !== null) {
		const type = fields.find((field) => field.id === id)?.data_type ?? 'text';
		const have = document.fields[id];
		const value = have ?? (check.suggestion as ApiValue | null | undefined);
		return value === undefined || value === null ? emptyValue(type) : toInput(type, value);
	}
	if (!isBasicField(check.field)) return '';
	const have = storedValue(document, check.field);
	if (check.field === 'tags') {
		if (have?.length) return [...have];
		return Array.isArray(check.suggestion) ? (check.suggestion as string[]) : [];
	}
	return have ?? (typeof check.suggestion === 'string' ? check.suggestion : '');
}
