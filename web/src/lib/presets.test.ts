import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import {
	counts,
	countsText,
	decided,
	Decisions,
	exportPreset,
	fileName,
	KIND_NAMES,
	KIND_TITLES,
	namedBy,
	optionsOf
} from '#lib/presets.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { presetThingOf, presetPreviewOf } from '#lib/testing/presets.ts';

describe('presets', () => {
	it('names each kind, for one thing and for several', () => {
		const words = (names: Record<string, () => string>) =>
			Object.fromEntries(Object.entries(names).map(([kind, name]) => [kind, name()]));
		expect(words(KIND_NAMES)).toEqual({
			document_type: 'Document type',
			document_type_group: 'Type group',
			field: 'Field',
			tag: 'Document tag',
			contact_group: 'Contact group',
			topic: 'Topic',
			webhook: 'Webhook',
			rule: 'Rule',
			lens: 'Lens',
			contact: 'Contact',
			space: 'Space',
			user: 'User',
			mailbox: 'Mailbox',
			folder: 'Intake folder'
		});
		expect(words(KIND_TITLES)).toEqual({
			document_type: 'Document types',
			document_type_group: 'Type groups',
			field: 'Fields',
			tag: 'Document tags',
			contact_group: 'Contact groups',
			topic: 'Topics',
			webhook: 'Webhooks',
			rule: 'Rules',
			lens: 'Lenses'
		});
	});

	it('names the file of a thing as lekto-presets does', () => {
		expect(fileName('Fällig am')).toBe('faellig-am.yaml');
		expect(fileName('Größe & Maße')).toBe('groesse-masse.yaml');
		expect(fileName('Café Crème')).toBe('cafe-creme.yaml');
		expect(fileName('  Strom/Gas  ')).toBe('strom-gas.yaml');
		expect(fileName('???')).toBe('preset.yaml');
		// A decomposed umlaut (macOS file names, pasted text) is written out as a precomposed one.
		expect(fileName('Fa\u0308llig am')).toBe('faellig-am.yaml');
	});

	it('keeps one decision per thing, names regardless of case, and leaves the old ones', () => {
		const first = new Decisions().with({
			kind: 'tag',
			name: 'Steuer',
			target: 'create',
			overwrite: false,
			enabled: true
		});
		const second = first.with({
			kind: 'tag',
			name: 'steuer',
			target: 'skip',
			overwrite: false,
			enabled: true
		});
		expect(first.of('tag', 'STEUER')?.target).toBe('create');
		expect(second.list).toEqual([
			{ kind: 'tag', name: 'steuer', target: 'skip', overwrite: false, enabled: true }
		]);
		// Another kind of the same name is another thing.
		expect(second.of('document_type', 'Steuer')).toBeUndefined();
	});

	it('decides a thing as the preview proposes, with what was decided and the change on it', () => {
		const thing = presetThingOf({ kind: 'rule', name: 'Abschlag', target: 'create' });
		expect(decided(new Decisions(), thing, {})).toEqual({
			kind: 'rule',
			name: 'Abschlag',
			target: 'create',
			overwrite: false,
			enabled: true
		});
		const off = new Decisions().with(decided(new Decisions(), thing, { enabled: false }));
		expect(decided(off, thing, { target: 'skip' })).toMatchObject({
			target: 'skip',
			enabled: false
		});
		// A reference nobody assigned is left out until one is.
		expect(decided(new Decisions(), { ...thing, target: null }, {}).target).toBe('skip');
	});

	it('sends nothing of a thing to assign before its target is chosen', () => {
		const thing = presetThingOf();
		const open = new Decisions().with(decided(new Decisions(), thing, { target: 'map', id: null }));
		expect(open.of(thing.kind, thing.name)?.target).toBe('map');
		expect(open.list).toEqual([]);
		const chosen = open.with(decided(open, thing, { id: 'type-1' }));
		expect(chosen.list).toEqual([expect.objectContaining({ target: 'map', id: 'type-1' })]);
	});

	it('counts what an import does: one that differs changes only when overwritten, one the same goes unsaid', () => {
		const preview = presetPreviewOf([
			presetThingOf({ name: 'A', target: 'create' }),
			presetThingOf({ name: 'B', target: 'existing', status: 'different', overwrite: true }),
			presetThingOf({ name: 'C', target: 'existing', status: 'different', overwrite: false }),
			presetThingOf({ name: 'D', target: 'existing', status: 'same', overwrite: true }),
			presetThingOf({ name: 'E', target: 'map' }),
			presetThingOf({ name: 'F', target: 'skip' }),
			presetThingOf({
				name: 'G',
				target: 'create',
				refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'X' } }
			})
		]);
		expect(counts(preview)).toEqual({ created: 1, changed: 1, mapped: 1, refused: 1 });
		expect(countsText(counts(preview))).toEqual([
			m.preset_count_created({ count: '1' }),
			m.preset_count_changed({ count: '1' }),
			m.preset_count_mapped({ count: '1' }),
			m.preset_count_refused({ count: '1' })
		]);
		expect(countsText(counts(presetPreviewOf([presetThingOf({ target: 'skip' })])))).toEqual([]);
	});

	it.each([
		[{ kind: 'document_type', id: 'x', fields: true }, '/api/v1/document-types/x/export'],
		[{ kind: 'tag', id: 'x' }, '/api/v1/tags/x/export'],
		[{ kind: 'field', id: 'x' }, '/api/v1/fields/x/export'],
		[{ kind: 'rule', id: 'x' }, '/api/v1/rules/x/export'],
		[{ kind: 'webhook', id: 'x' }, '/api/v1/webhooks/x/export'],
		[{ kind: 'lens', id: 'x' }, '/api/v1/lenses/x/export']
	] as const)('exports %o from its own place', async (what, path) => {
		const api = fakeApi({ [`GET ${path}`]: () => ({ yaml: 'preset' }) });
		vi.stubGlobal('fetch', api);
		expect(await exportPreset(what)).toBe('preset');
		expect(calls(api)[0].split('?')[0]).toBe(`GET ${path}`);
	});

	it('says which things of the preview bring one along', () => {
		const preview = presetPreviewOf([
			presetThingOf({ name: 'Rechnung', needs: [{ kind: 'field', name: 'betrag' }] }),
			presetThingOf({ kind: 'field', name: 'Betrag' })
		]);
		expect(namedBy(preview, { kind: 'field', name: 'Betrag' })).toEqual(['Rechnung']);
		expect(namedBy(preview, { kind: 'document_type', name: 'Rechnung' })).toEqual([]);
	});

	it('offers to assign to only the spaces one may write to', () => {
		const lookup = lookupOf({
			spaces: [
				{ id: 's1', name: 'Haus', role: 'edit' },
				{ id: 's2', name: 'Verein', role: 'read' }
			]
		});
		const found = optionsOf('space', { ...lookup, lenses: [] }, undefined);
		expect(found.map((option) => option.value)).toEqual(['s1']);
	});

	it('offers to assign only ones of the same kind, as the pickers name them', () => {
		const lookup = {
			...lookupOf({
				contacts: [{ id: 'c1', name: 'Stadtwerke', aliases: ['SWM'] }],
				tags: [
					{ id: 't1', name: 'Steuer' },
					{ id: 't2', name: 'Strom', path: ['Haus', 'Strom'] },
					{ id: 'g1', name: 'Versorger', scope: 'contact' }
				],
				users: [
					{ id: 'u1', username: 'erika' },
					{ id: 'u2', username: 'max', active: false }
				]
			}),
			lenses: [{ id: 'l1', name: 'Offen' }]
		};
		expect(optionsOf('tag', lookup, undefined).map((option) => option.value)).toEqual(['t1', 't2']);
		expect(optionsOf('tag', lookup, undefined)[1].hint).toBe('Haus › Strom');
		expect(optionsOf('contact_group', lookup, undefined).map((option) => option.value)).toEqual([
			'g1'
		]);
		expect(optionsOf('contact', lookup, undefined)).toEqual([
			{ value: 'c1', label: 'Stadtwerke', keywords: 'SWM' }
		]);
		expect(optionsOf('user', lookup, undefined).map((option) => option.value)).toEqual(['u1']);
		expect(optionsOf('lens', lookup, undefined)).toEqual([{ value: 'l1', label: 'Offen' }]);
		// Webhooks only where the caller sees them.
		expect(optionsOf('webhook', lookup, undefined)).toEqual([]);
	});
});
