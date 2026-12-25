import { describe, expect, it } from 'vitest';
import type { Values } from '#lib/masterdata-api.ts';
import {
	DraftNames,
	draftField,
	draftFields,
	draftId,
	draftItem,
	draftTags,
	draftTypes,
	fieldSettings,
	itemSettings,
	templateKey
} from '#lib/preset-drafts.ts';
import { Decisions } from '#lib/presets.ts';
import cases from '#lib/template-key-cases.json';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetThingOf, presetPreviewOf, presetReferenceOf } from '#lib/testing/presets.ts';

const TYPE = presetThingOf({
	kind: 'document_type',
	name: 'Kontoauszug',
	settings: {
		description: 'Auszug eines Kontos',
		groups: ['Finanzen', 'Haus'],
		icon: 'landmark',
		retention: { base: 'field', field: 'Fällig am', shift: { years: 10 } }
	}
});
const GROUP = presetThingOf({ kind: 'document_type_group', name: 'Finanzen' });
const FIELD = presetThingOf({
	kind: 'field',
	name: 'Fällig am',
	settings: { data_type: 'date', document_types: ['Kontoauszug', 'Rechnung'] }
});
const PREVIEW = presetPreviewOf(
	[TYPE, GROUP, FIELD],
	[
		presetReferenceOf({
			kind: 'document_type',
			name: 'Rechnung',
			placeholder: false,
			existing_id: 'type-here',
			target: 'existing',
			id: 'type-here'
		})
	]
);
const LOOKUP = lookupOf({
	documentTypes: [{ id: 'type-here', name: 'Rechnung' }],
	tags: [{ id: 'haus', name: 'Haus', scope: 'document_type' }]
});

const names = new DraftNames(PREVIEW, new Decisions(), LOOKUP);

describe('a thing an import makes, in its editor', () => {
	// The cases the core's `template_key` is checked with too
	// (`backend/tests/unit/test_template_keys_web.py`).
	it.each(cases)('keys a field as Lekto does: %o', ({ name, key }) => {
		expect(templateKey(name)).toBe(key);
	});

	it('takes a name for what the import makes, what it refers to, or the one here', () => {
		expect(names.id('document_type_group', 'Finanzen')).toBe(
			draftId('document_type_group', 'Finanzen')
		);
		expect(names.id('document_type_group', 'haus')).toBe('haus');
		expect(names.id('document_type', 'Rechnung')).toBe('type-here');
		expect(names.id('document_type', 'Unbekannt')).toBeNull();
		expect(names.name('document_type_group', draftId('document_type_group', 'Finanzen'))).toBe(
			'Finanzen'
		);
		expect(names.name('document_type', 'type-here')).toBe('Rechnung');
	});

	it('fills a type in with ids and gives back its settings by name', () => {
		const item = draftItem(TYPE, names);
		expect(item).toMatchObject({
			name: 'Kontoauszug',
			description: 'Auszug eines Kontos',
			group_ids: [draftId('document_type_group', 'Finanzen'), 'haus'],
			icon: 'landmark',
			retention: { base: 'field', field_id: draftId('field', 'Fällig am'), shift: { years: 10 } }
		});
		const values = {
			description: 'Ein Auszug',
			title_pattern: null,
			group_ids: ['haus'],
			relation_target: false,
			icon: null
		} as unknown as Values;
		expect(itemSettings(TYPE, values, item, names)).toEqual({
			description: 'Ein Auszug',
			title_pattern: null,
			groups: ['Haus'],
			relation_target: false,
			icon: null,
			// Unchanged in the editor, as the preset has it.
			retention: { base: 'field', field: 'Fällig am', shift: { years: 10 } }
		});
	});

	it('fills a field in and gives back its types by name', () => {
		const field = draftField(FIELD, names);
		expect(field).toMatchObject({
			key: 'faellig_am',
			data_type: 'date',
			document_type_ids: [draftId('document_type', 'Kontoauszug'), 'type-here'],
			assignment: 'auto'
		});
		expect(
			fieldSettings(
				FIELD,
				{
					data_type: 'date',
					description: null,
					assignment: 'manual',
					position: 3,
					document_type_ids: null,
					required: true,
					required_document_type_ids: []
				},
				names
			)
		).toEqual({
			data_type: 'date',
			description: null,
			assignment: 'manual',
			template: null,
			position: 3,
			document_types: null,
			required: true,
			required_document_types: [],
			choices: []
		});
	});

	it('offers in the pickers what is here and what the import makes', () => {
		expect(draftTags(LOOKUP, names).map((tag) => [tag.id, tag.scope])).toEqual([
			['haus', 'document_type'],
			[draftId('document_type_group', 'Finanzen'), 'document_type']
		]);
		expect(draftTypes(LOOKUP, names).map((type) => type.id)).toEqual([
			'type-here',
			draftId('document_type', 'Kontoauszug')
		]);
	});
});

describe('a change made in the editor of a tag or field an import makes', () => {
	const parent = presetThingOf({ kind: 'tag', name: 'Wohnen' });
	const tag = presetThingOf({
		kind: 'tag',
		name: 'Miete',
		settings: {
			parent: 'Wohnen',
			shown: false,
			color: 'red',
			retention: { base: 'field', field: 'Fällig am', shift: { years: 10 } }
		}
	});
	const state = presetThingOf({
		kind: 'field',
		name: 'Stand',
		settings: { data_type: 'choice', assignment: 'template', template: '{{title}}' }
	});
	const refused = presetThingOf({
		kind: 'tag',
		name: 'Fremd',
		refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'X' } }
	});
	const within = new DraftNames(
		presetPreviewOf([parent, tag, state, refused, FIELD]),
		new Decisions(),
		LOOKUP
	);

	it('opens a tag as the preset has it and keeps every setting changed', () => {
		const item = draftItem(tag, within);
		expect(item).toMatchObject({
			parent_id: draftId('tag', 'Wohnen'),
			shown: false,
			color: 'red'
		});
		const values = {
			icon: 'home',
			retention: { never: true },
			parent_id: item.parent_id,
			assignment: 'manual',
			shown: true,
			color: 'blue'
		} as unknown as Values;
		expect(itemSettings(tag, values, item, within)).toEqual({
			icon: 'home',
			retention: { never: true },
			parent: 'Wohnen',
			assignment: 'manual',
			shown: true,
			color: 'blue'
		});
	});

	it('opens a field with its assignment and template and keeps its choices', () => {
		const field = draftField(state, within);
		expect(field).toMatchObject({ assignment: 'template', template: '{{title}}' });
		expect(
			fieldSettings(
				state,
				{
					data_type: 'choice',
					description: null,
					assignment: 'template',
					template: '{{correspondent}}',
					position: 0,
					document_type_ids: null,
					required: false,
					required_document_type_ids: [],
					choices: ['Neu', 'Alt']
				},
				within
			)
		).toMatchObject({ template: '{{correspondent}}', choices: ['Neu', 'Alt'] });
	});

	it('offers what is made under its own id, a refused one not at all', () => {
		expect(draftFields(LOOKUP, within).map((field) => field.id)).toEqual([
			draftId('field', 'Stand'),
			draftId('field', 'Fällig am')
		]);
		expect(draftTags(LOOKUP, within).map((each) => each.name)).toEqual(['Haus', 'Wohnen', 'Miete']);
	});

	it('takes a name for the one assigned here, and for the one the import decided on', () => {
		const mapped = presetThingOf({ kind: 'tag', name: 'Alt', target: 'map' });
		const reference = presetReferenceOf({
			kind: 'tag',
			name: 'Neu',
			placeholder: false,
			existing_id: 'found',
			target: 'map',
			id: 'chosen'
		});
		const assigned = new DraftNames(
			presetPreviewOf([mapped], [reference]),
			new Decisions([
				{ kind: 'tag', name: 'Alt', target: 'map', id: 'mine', overwrite: false, enabled: true }
			]),
			LOOKUP
		);
		expect([assigned.id('tag', 'Alt'), assigned.id('tag', 'Neu')]).toEqual(['mine', 'chosen']);
	});
});
