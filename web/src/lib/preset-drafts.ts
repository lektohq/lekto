/**
 * A thing an import makes, edited in its full editor before the import (web/DESIGN.md,
 * "Presets"): its settings as a preset writes them, by names, turned into what the editors take,
 * by ids, and back. A name stands for a thing of the import first (one it makes has an id of its
 * own here, `draftId`; one taken or assigned the id of the one here), else for the one here of
 * that name (`docs/use/master-data.md`).
 */
import type { components } from '#lib/api/schema.ts';
import type { Item, Values } from '#lib/masterdata-api.ts';
import type {
	DocumentType,
	FieldDefinition,
	Lookup,
	Tag,
	TagScope
} from '#lib/masterdata.svelte.ts';
import {
	type Decisions,
	keyOf,
	type PresetKind,
	type PresetPreview,
	type PresetThing,
	TAG_SCOPES
} from '#lib/presets.ts';
import type { Period } from '#lib/resubmission.ts';

type Settings = Record<string, unknown>;
type DataType = components['schemas']['FieldType'];

/** The kinds a thing of the import is edited of before it is made: a type, a tag, a field. */
export const DRAFT_KINDS: readonly PresetKind[] = [
	'document_type',
	'field',
	'tag',
	'contact_group',
	'document_type_group',
	'topic'
];

const DRAFT = 'preset:';

/** The id a thing the import makes has in its editors until it is made. */
export function draftId(kind: PresetKind, name: string): string {
	return `${DRAFT}${keyOf(kind, name)}`;
}

/** A field's name as templates write it, as Lekto keys it (`Fällig am` → `faellig_am`). */
export function templateKey(name: string): string {
	const key =
		name
			.toLocaleLowerCase()
			.replaceAll('ä', 'ae')
			.replaceAll('ö', 'oe')
			.replaceAll('ü', 'ue')
			.replaceAll('ß', 'ss')
			.normalize('NFKD')
			.replace(/[̀-ͯ]/g, '')
			.replace(/[^a-z0-9]+/g, '_')
			.replace(/^_+|_+$/g, '') || 'field';
	return /^\d/.test(key) ? `f_${key}` : key;
}

/** The ids the names of an import stand for, and back, as the preview stands. */
export class DraftNames {
	constructor(
		private readonly preview: PresetPreview,
		private readonly decisions: Decisions,
		private readonly lookup: Lookup
	) {}

	/** The things here of `kind`, by id and name. */
	private here(kind: PresetKind): readonly { id: string; name: string }[] {
		const scope = TAG_SCOPES[kind];
		if (scope) return this.lookup.tags.filter((tag) => tag.scope === scope);
		if (kind === 'document_type') return this.lookup.documentTypes;
		if (kind === 'field') return this.lookup.fields;
		return [];
	}

	private thing(kind: PresetKind, name: string): PresetThing | undefined {
		const wanted = keyOf(kind, name);
		return this.preview.things.find((thing) => keyOf(thing.kind, thing.name) === wanted);
	}

	/** The id `name` stands for: one the import makes, takes or assigns, else the one here of
	 * that name; null for none (left out, or unknown here). */
	id(kind: PresetKind, name: string): string | null {
		const thing = this.thing(kind, name);
		if (thing) {
			if (thing.target === 'create') return draftId(kind, name);
			if (thing.target === 'existing') return thing.existing_id;
			if (thing.target === 'map') return this.decisions.of(kind, name)?.id ?? null;
			return null;
		}
		const wanted = keyOf(kind, name);
		const reference = this.preview.references.find(
			(each) => keyOf(each.kind, each.name) === wanted
		);
		if (reference) return reference.id ?? reference.existing_id;
		return this.here(kind).find((each) => keyOf(kind, each.name) === wanted)?.id ?? null;
	}

	/** The name `id` goes by in the preset: the thing of the import that stands for it, else the
	 * one here's; null for none. */
	name(kind: PresetKind, id: string): string | null {
		for (const thing of this.preview.things) {
			if (thing.kind === kind && this.id(kind, thing.name) === id) return thing.name;
		}
		for (const reference of this.preview.references) {
			if (reference.kind === kind && (reference.id ?? reference.existing_id) === id)
				return reference.name;
		}
		return this.here(kind).find((each) => each.id === id)?.name ?? null;
	}

	ids(kind: PresetKind, names: unknown): string[] {
		return texts(names).flatMap((name) => this.id(kind, name) ?? []);
	}

	names(kind: PresetKind, ids: readonly string[]): string[] {
		return ids.flatMap((id) => this.name(kind, id) ?? []);
	}

	/** The things of `kind` the import makes. */
	made(kind: PresetKind): PresetThing[] {
		return this.preview.things.filter(
			(thing) => thing.kind === kind && thing.target === 'create' && thing.refused === null
		);
	}
}

function texts(value: unknown): string[] {
	return Array.isArray(value) ? value.filter((each) => typeof each === 'string') : [];
}

function text(value: unknown): string | null {
	return typeof value === 'string' && value !== '' ? value : null;
}

/** A retention period as the editors take it: `field_id` for the preset's `field`. */
function periodIn(value: unknown, names: DraftNames): Period | null {
	if (value === null || typeof value !== 'object') return null;
	const { field, ...rest } = value as Settings;
	const fieldId = typeof field === 'string' ? names.id('field', field) : null;
	return { ...rest, ...(fieldId ? { field_id: fieldId } : {}) } as Period;
}

/** A retention period as a preset writes it: `field` for `field_id`. */
function periodOut(period: Period | null | undefined, names: DraftNames): unknown {
	if (!period) return null;
	if ('never' in period) return { never: true };
	const { field_id: fieldId, ...rest } = period;
	const field = fieldId ? names.name('field', fieldId) : null;
	return { ...rest, ...(field ? { field } : {}) };
}

/** The scope of a tag of `kind`. */
function scopeOf(kind: PresetKind): TagScope {
	return TAG_SCOPES[kind] ?? 'document';
}

/** A type or tag the import makes, as its editor (`MasterDataDialog`) fills in. */
export function draftItem(thing: PresetThing, names: DraftNames): Item {
	const settings = thing.settings as Settings;
	const common = {
		id: '',
		name: thing.name,
		created_at: '',
		icon: text(settings.icon),
		retention: periodIn(settings.retention, names)
	};
	if (thing.kind === 'document_type') {
		return {
			...common,
			description: text(settings.description),
			title_pattern: text(settings.title_pattern),
			group_ids: names.ids('document_type_group', settings.groups),
			relation_target: settings.relation_target === true
		};
	}
	const parent = text(settings.parent);
	return {
		...common,
		scope: scopeOf(thing.kind),
		parent_id: parent ? names.id(thing.kind, parent) : null,
		...(settings.assignment === 'manual' || settings.assignment === 'auto'
			? { assignment: settings.assignment }
			: {}),
		...(typeof settings.shown === 'boolean' ? { shown: settings.shown } : {}),
		color: text(settings.color)
	};
}

/** The settings of a type or tag as its editor took them, in the preset's words; what the
 * editor does not show stays as it was. */
export function itemSettings(
	thing: PresetThing,
	values: Values,
	before: Item,
	names: DraftNames
): Settings {
	const settings: Settings = {
		...thing.settings,
		icon: values.icon,
		retention: periodOut(
			values.retention !== undefined ? values.retention : before.retention,
			names
		)
	};
	if (thing.kind === 'document_type') {
		return {
			...settings,
			description: values.description,
			title_pattern: values.title_pattern,
			groups: names.names('document_type_group', values.group_ids),
			relation_target: values.relation_target
		};
	}
	return {
		...settings,
		parent: values.parent_id ? names.name(thing.kind, values.parent_id) : null,
		assignment: values.assignment,
		shown: values.shown,
		color: values.color
	};
}

/** A field the import makes, as its editor (`FieldDialog`) fills in. */
export function draftField(thing: PresetThing, names: DraftNames): FieldDefinition {
	const settings = thing.settings as Settings;
	const types = settings.document_types;
	return {
		id: '',
		name: thing.name,
		key: templateKey(thing.name),
		data_type: (text(settings.data_type) ?? 'text') as DataType,
		document_type_ids:
			types === null || types === undefined ? null : names.ids('document_type', types),
		choices: texts(settings.choices),
		required: settings.required === true,
		required_document_type_ids: names.ids('document_type', settings.required_document_types),
		description: text(settings.description),
		assignment:
			settings.assignment === 'manual' || settings.assignment === 'template'
				? settings.assignment
				: 'auto',
		template: text(settings.template),
		position: typeof settings.position === 'number' ? settings.position : 0,
		created_at: ''
	};
}

/** What the field editor took, as it would send it. */
export interface FieldBody {
	data_type: DataType;
	description: string | null;
	assignment: components['schemas']['Assignment'];
	template?: string;
	position: number;
	document_type_ids: string[] | null;
	required: boolean;
	required_document_type_ids: string[];
	choices?: string[];
}

/** The settings of a field as its editor took them, in the preset's words. */
export function fieldSettings(thing: PresetThing, body: FieldBody, names: DraftNames): Settings {
	return {
		...thing.settings,
		data_type: body.data_type,
		description: body.description,
		assignment: body.assignment,
		template: body.assignment === 'template' ? (body.template ?? null) : null,
		position: body.position,
		document_types:
			body.document_type_ids === null ? null : names.names('document_type', body.document_type_ids),
		required: body.required,
		required_document_types: names.names('document_type', body.required_document_type_ids),
		choices: body.data_type === 'choice' ? (body.choices ?? []) : []
	};
}

/** The tags here with those the import makes, as the editors' pickers offer them. */
export function draftTags(lookup: Lookup, names: DraftNames): Tag[] {
	const made = (['tag', 'contact_group', 'document_type_group', 'topic'] as const).flatMap((kind) =>
		names.made(kind).map((thing): Tag => {
			const item = draftItem(thing, names);
			const parent = lookup.tags.find((tag) => tag.id === item.parent_id);
			const parentName = item.parent_id ? names.name(kind, item.parent_id) : null;
			return {
				id: draftId(kind, thing.name),
				name: thing.name,
				created_at: '',
				scope: scopeOf(kind),
				parent_id: item.parent_id ?? null,
				path: parent
					? [...parent.path, thing.name]
					: parentName
						? [parentName, thing.name]
						: [thing.name],
				assignment: item.assignment ?? 'auto',
				shown: item.shown ?? true,
				icon: item.icon ?? null,
				color: item.color ?? null,
				closed_at: null,
				closed: false,
				retention: item.retention ?? null
			};
		})
	);
	return [...lookup.tags, ...made];
}

/** The document types here with those the import makes. */
export function draftTypes(lookup: Lookup, names: DraftNames): DocumentType[] {
	return [
		...lookup.documentTypes,
		...names.made('document_type').map((thing): DocumentType => ({
			id: draftId('document_type', thing.name),
			name: thing.name,
			created_at: '',
			key: templateKey(thing.name),
			description: null,
			title_pattern: null,
			group_ids: [],
			icon: null,
			relation_target: false,
			retention: null
		}))
	];
}

/** The fields here with those the import makes. */
export function draftFields(lookup: Lookup, names: DraftNames): FieldDefinition[] {
	return [
		...lookup.fields,
		...names.made('field').map((thing) => ({
			...draftField(thing, names),
			id: draftId('field', thing.name)
		}))
	];
}
