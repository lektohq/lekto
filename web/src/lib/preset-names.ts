/**
 * A preset gives the name of a thing where the API gives its id
 * (`backend/src/lekto/core/domain/preset_names.py`). For the texts of the rules, the periods and
 * the filters, which take the API's form, each name here is its own id: `withIds` puts it where
 * the id stands, `lookupOfNames` is the master data it is found in.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`.
 */
import { isFieldType } from '#lib/fields.ts';
import { texts } from '#lib/json.ts';
import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
import { keyOf, type PresetPreview } from '#lib/presets.ts';
import { own } from '#lib/utils.ts';

type FieldLook = Pick<FieldDefinition, 'data_type' | 'choices'>;
/** The fields an import may name, by `keyOf`: the words of their values depend on their type. */
export type NamedFields = ReadonlyMap<string, FieldLook>;

/** The fields `preview` holds and those here; one of both is the one here. */
export function namedFields(
	preview: Pick<PresetPreview, 'things'>,
	lookup: Pick<Lookup, 'fields'>
): NamedFields {
	const fields = new Map<string, FieldLook>();
	for (const { kind, name, settings } of preview.things) {
		const type = settings.data_type;
		if (kind === 'field' && isFieldType(type))
			fields.set(keyOf(kind, name), { data_type: type, choices: texts(settings.choices) });
	}
	for (const field of lookup.fields) fields.set(keyOf('field', field.name), field);
	return fields;
}

/** What a part of a setting names, by the API's keys without `_id`. */
const NAMED = [
	'contact',
	'contact_group',
	'document_type',
	'document_type_group',
	'field',
	'space',
	'tag',
	'topic',
	'user',
	'webhook'
];
/** The API's key for a preset's: `contact_id` for `contact`, `tag_ids` for `tags`, `not_tag_ids`
 * for `not_tags`. */
const ID_KEYS: Record<string, string> = Object.fromEntries(
	NAMED.flatMap((kind) => [
		[kind, `${kind}_id`],
		[`${kind}s`, `${kind}_ids`],
		[`not_${kind}s`, `not_${kind}_ids`]
	])
);
/** The same in a condition, whose `field` says what it looks at. */
const CONDITION_KEYS: Record<string, string> = { field_name: 'field_id' };

/** A part of a preset's setting (a period, a date, conditions, a step, a filter) with the API's
 * keys, each name in the place of an id. */
export function withIds(value: unknown): unknown {
	if (Array.isArray(value)) return value.map(withIds);
	if (value === null || typeof value !== 'object') return value;
	const keys = 'op' in value ? CONDITION_KEYS : ID_KEYS;
	return Object.fromEntries(
		Object.entries(value).map(([key, part]) => [own(keys, key) ?? key, withIds(part)])
	);
}

/** Every text in `value`, the names among them. */
function textsIn(value: unknown): string[] {
	if (typeof value === 'string') return [value];
	return value !== null && typeof value === 'object' ? Object.values(value).flatMap(textsIn) : [];
}

/** Master data that has every name in `value` as a thing of each kind, its name its id; a field
 * with the type of the one in `fields`. */
export function lookupOfNames(value: unknown, fields: NamedFields): Lookup {
	const things = [...new Set(textsIn(value))].map((name) => ({ id: name, name, created_at: '' }));
	const look = { document_count: null, description: null, icon: null, retention: null };
	return {
		contacts: things.map((thing) => ({
			...thing,
			document_count: null,
			aliases: [],
			identifiers: [],
			group_ids: [],
			topic_ids: [],
			logo: null,
			logo_failure: null,
			version: 0
		})),
		documentTypes: things.map((thing) => ({
			...thing,
			...look,
			key: '',
			title_pattern: null,
			group_ids: [],
			relation_target: false
		})),
		tags: things.map((thing) => ({
			...thing,
			...look,
			scope: 'document',
			parent_id: null,
			path: [thing.name],
			assignment: 'auto',
			shown: true,
			color: null,
			closed_at: null,
			closed: false,
			contact_count: null,
			document_type_count: null
		})),
		fields: things.map((thing) => {
			const known = fields.get(keyOf('field', thing.name));
			return {
				...thing,
				key: '',
				data_type: known?.data_type ?? 'text',
				choices: known?.choices ?? [],
				document_type_ids: null,
				required: false,
				required_document_type_ids: [],
				description: null,
				assignment: 'auto',
				template: null,
				position: 0,
				document_count: null
			};
		}),
		spaces: things.map((thing) => ({
			...thing,
			personal_of: null,
			description: null,
			role: 'read',
			members: [],
			version: 0
		})),
		users: things.map(({ id }) => ({ id, username: id, active: true })),
		webhooks: things.map((thing) => ({ ...thing, owner_id: '' })),
		mailboxes: things.map((thing) => ({ ...thing, keywords: [] })),
		folders: things
	};
}
