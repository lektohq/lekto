import { describe, expect, it } from 'vitest';
import { quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	comesWith,
	counts,
	countsText,
	decided,
	Decisions,
	fileName,
	optionsOf,
	settingLabel,
	settingValue,
	type PresetPreview,
	type PresetThing
} from '#lib/presets.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

/** A thing of a preview: a document type to make, unless the test says otherwise. */
function thingOf(given: Partial<PresetThing> = {}): PresetThing {
	return {
		kind: 'document_type',
		name: 'Rechnung',
		line: 1,
		file: null,
		target: 'create',
		status: 'new',
		existing_id: null,
		differences: [],
		settings: {},
		here: null,
		skipped: [],
		needs: [],
		refused: null,
		overwrite: false,
		in_preset: true,
		...given
	};
}

function previewOf(things: PresetThing[]): PresetPreview {
	return { things, references: [], notes: [] };
}

describe('presets', () => {
	it('names the file of a thing as lekto-presets does', () => {
		expect(fileName('Fällig am')).toBe('faellig-am.yaml');
		expect(fileName('Größe & Maße')).toBe('groesse-masse.yaml');
		expect(fileName('Café Crème')).toBe('cafe-creme.yaml');
		expect(fileName('  Strom/Gas  ')).toBe('strom-gas.yaml');
		expect(fileName('???')).toBe('preset.yaml');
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
		const thing = thingOf({ kind: 'rule', name: 'Abschlag', target: 'create' });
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

	it('counts what an import does: one that differs changes only when overwritten', () => {
		const preview = previewOf([
			thingOf({ name: 'A', target: 'create' }),
			thingOf({ name: 'B', target: 'existing', status: 'different', overwrite: true }),
			thingOf({ name: 'C', target: 'existing', status: 'different', overwrite: false }),
			thingOf({ name: 'D', target: 'existing', status: 'same' }),
			thingOf({ name: 'E', target: 'map' }),
			thingOf({ name: 'F', target: 'skip' }),
			thingOf({
				name: 'G',
				target: 'create',
				refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'X' } }
			})
		]);
		expect(counts(preview)).toEqual({ created: 1, changed: 1, mapped: 1, same: 2, refused: 1 });
		expect(countsText(counts(preview))).toEqual([
			m.preset_count_created({ count: '1' }),
			m.preset_count_changed({ count: '1' }),
			m.preset_count_mapped({ count: '1' }),
			m.preset_count_same({ count: '2' }),
			m.preset_count_refused({ count: '1' })
		]);
		expect(countsText(counts(previewOf([thingOf({ target: 'skip' })])))).toEqual([]);
	});

	it('says which things of the preview bring one along', () => {
		const preview = previewOf([
			thingOf({ name: 'Rechnung', needs: [{ kind: 'field', name: 'betrag' }] }),
			thingOf({ kind: 'field', name: 'Betrag' })
		]);
		expect(comesWith(preview, { kind: 'field', name: 'Betrag' })).toBe(
			m.preset_comes_with({ names: quoted('Rechnung') })
		);
		expect(comesWith(preview, { kind: 'document_type', name: 'Rechnung' })).toBe('');
	});

	it('writes a setting in one line, in the words of the UI', () => {
		expect(settingLabel('event_types')).toBe(m.webhook_events());
		expect(settingLabel('unknown_setting')).toBe('unknown_setting');
		expect(settingValue(null)).toBe('—');
		expect(settingValue('')).toBe('—');
		expect(settingValue([])).toBe('—');
		expect(settingValue(true)).toBe(m.value_yes());
		expect(settingValue(['Haus', 'Auto'])).toBe('Haus, Auto');
		expect(settingValue({ amount: 3, unit: 'years', end: null })).toBe('amount: 3 · unit: years');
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
