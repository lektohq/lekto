/**
 * The names of a document's fields in checks, decisions, rule reports and the log, as the API
 * gives them (`x-check-fields`, a test holds them equal); a custom field is `field:<id>`.
 */
export const CHECK_FIELDS = [
	'contact',
	'document_type',
	'topic',
	'tags',
	'document_date',
	'title',
	'space',
	'review'
] as const;

export type CheckField = (typeof CHECK_FIELDS)[number];

const PREFIX = 'field:';

/** The name of the custom field `id`. */
export const fieldKey = (id: string): `${typeof PREFIX}${string}` => `${PREFIX}${id}`;

/** The id of a custom field from its name; null for another field. */
export function fieldId(name: string): string | null {
	return name.startsWith(PREFIX) ? name.slice(PREFIX.length) : null;
}

/** Whether `name` (from the API) is one of `fields`. */
export function isCheckField<T extends CheckField>(name: unknown, ...fields: T[]): name is T {
	return (fields as unknown[]).includes(name);
}
