// Why it is built so: `.knowledge/closed/audit-frontend-lib-a.md`.
import { waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import {
	codeSpans,
	evidenceLabel,
	factCounts,
	factFilterLabel,
	parseFactFilter,
	grouped,
	holderLabel,
	inUnits,
	pageRanges,
	quoteStretches,
	segmentsOf,
	shown,
	spanMarks,
	strengthLabel,
	type Facts
} from './facts.ts';
import openapi from '../../openapi.json';
import { knowRef } from '#lib/testing/refs.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { isKind, kindLabel } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';

const CONTACT = 'contact-1';

const FACTS: Facts = {
	contact_id: CONTACT,
	editable: false,
	named: [
		{
			contact_id: CONTACT,
			name: 'Muster GmbH',
			alias: false,
			in_text: true,
			in_code: true,
			spans: [{ start: 0, end: 10, locations: [] }]
		}
	],
	identifiers: [
		{
			kind: 'iban',
			value: 'DE89370400440532013000',
			contact_id: CONTACT,
			in_text: true,
			in_code: true,
			origins: ['pattern', 'code'],
			state: 'found',
			kept: true,
			spans: [{ start: 20, end: 47, locations: [] }],
			other_contacts: null
		},
		{
			kind: 'customer_number',
			value: '55667788',
			contact_id: 'contact-2',
			in_text: true,
			in_code: false,
			origins: ['pattern'],
			state: 'found',
			kept: true,
			spans: [],
			other_contacts: null
		},
		{
			kind: 'customer_number',
			value: '12345678',
			contact_id: null,
			in_text: true,
			in_code: false,
			origins: ['pattern'],
			state: 'found',
			kept: true,
			spans: [{ start: 60, end: 69, locations: [] }],
			other_contacts: 0
		}
	],
	codes: [
		{
			format: 'QR Code',
			text: 'BCD',
			places: [{ page: 1, boxes: [{ x: 0.7, y: 0.8, width: 0.1, height: 0.1 }] }],
			giro: {
				name: 'Muster GmbH',
				iban: 'DE89370400440532013000',
				bic: null,
				amount: { amount: '123.45', currency: 'EUR' },
				purpose: null
			},
			identifiers: [{ kind: 'iban', value: 'DE89370400440532013000' }],
			fields: []
		}
	]
};

describe('pages and marks', () => {
	it('finds where each page starts, as the text view splits it', () => {
		const text = 'one\n\f\ntwo\fthree';
		const ranges = pageRanges(text);
		expect(ranges.map((range) => text.slice(range.start, range.end))).toEqual(
			text.split(/\n?\f\n?/)
		);
	});

	it('marks the stretches of a page within the marks', () => {
		const text = 'abcdefghij';
		expect(
			segmentsOf(text, { start: 2, end: 9 }, [
				{ start: 0, end: 4 },
				{ start: 6, end: 7 },
				{ start: 6, end: 8 }
			])
		).toEqual([
			{ text: 'cd', marked: true },
			{ text: 'ef', marked: false },
			{ text: 'g', marked: true },
			{ text: 'hi', marked: false }
		]);
		expect(segmentsOf(text, { start: 0, end: 3 }, [])).toEqual([{ text: 'abc', marked: false }]);
	});

	it('counts characters beyond the basic plane twice, as JavaScript does', () => {
		const text = 'a😀b IBAN';
		expect(inUnits('plain', [{ start: 1, end: 3 }])).toEqual([{ start: 1, end: 3 }]);
		expect(inUnits(text, [{ start: 4, end: 8 }])).toEqual([{ start: 5, end: 9 }]);
	});
});

describe('facts', () => {
	it('groups them by the document contact, others and none', () => {
		const groups = grouped(FACTS);
		expect(groups.own.map((item) => ('name' in item ? item.name : item.value))).toEqual([
			'Muster GmbH',
			'DE89370400440532013000'
		]);
		expect(groups.others.map((item) => ('value' in item ? item.value : ''))).toEqual(['55667788']);
		expect(groups.unknown.map((item) => item.value)).toEqual(['12345678']);
		expect(factCounts(FACTS)).toEqual({ evidence: 2, unknown: 1, codes: 1 });
	});

	it('sets the numbers of third parties apart, counted nowhere', () => {
		const payee = {
			...FACTS.identifiers.find((item) => !item.contact_id)!,
			holder: { kind: 'third_party' as const, name: null, source: 'rule' as const }
		};
		const facts = {
			...FACTS,
			identifiers: FACTS.identifiers.map((item) => (item.value === payee.value ? payee : item))
		};
		const groups = grouped(facts);
		expect(groups.third.map((item) => item.value)).toEqual([payee.value]);
		expect(groups.unknown).toEqual([]);
		expect(factCounts(facts)).toEqual({ evidence: 2, unknown: 0, codes: 1 });
	});

	it('counts no identifier rejected at a contact as unknown', () => {
		const facts = {
			...FACTS,
			identifiers: FACTS.identifiers.map((item) =>
				item.contact_id ? item : { ...item, rejected_at: 'contact-9' }
			)
		};
		expect(grouped(facts).unknown).toHaveLength(1);
		expect(factCounts(facts)).toEqual({ evidence: 2, unknown: 0, codes: 1 });
	});

	it('shows an IBAN in groups of four', () => {
		expect(shown({ kind: 'iban', value: 'DE89370400440532013000' })).toBe(
			'DE89 3704 0044 0532 0130 00'
		);
		expect(shown({ kind: 'customer_number', value: '12345678' })).toBe('12345678');
	});

	it('finds the content of a code in the text', () => {
		const code = FACTS.codes![0];
		expect(codeSpans(FACTS, code)).toEqual([
			{ start: 20, end: 47, locations: [] },
			{ start: 0, end: 10, locations: [] }
		]);
	});

	it('finds a quote however its lines and spaces fall, case aside', () => {
		const text = 'Rechnung   Nr. 4711\nGesamtbetrag      84,20 EUR\n\fgesamtbetrag 84,20 eur';
		const found = quoteStretches(text, ' Gesamtbetrag 84,20 EUR ');
		expect(found.map((stretch) => text.slice(stretch.start, stretch.end))).toEqual([
			'Gesamtbetrag      84,20 EUR',
			'gesamtbetrag 84,20 eur'
		]);
		// Its marks stand for themselves; at most a few places.
		expect(quoteStretches(text, 'Nr. 4711 Gesamtbetrag')).toEqual([{ start: 11, end: 32 }]);
		expect(quoteStretches(text, 'Nr 4711')).toEqual([]);
		expect(quoteStretches('a a a a a a a', 'a', 3)).toHaveLength(3);
		expect(quoteStretches(text, '  ')).toEqual([]);
	});

	it('marks a fact on each page it stands on, under its label', () => {
		const box = { x: 0.1, y: 0.2, width: 0.3, height: 0.01 };
		const spans = [
			{
				start: 0,
				end: 10,
				locations: [
					{ page: 1, boxes: [box] },
					{ page: 2, boxes: [box, box] }
				]
			},
			{ start: 40, end: 50, locations: [] }
		];
		expect(spanMarks(spans, 'IBAN')).toEqual([
			{ key: 'fact:0', label: 'IBAN', page: 1, boxes: [box], derived: false, pinned: false },
			{ key: 'fact:0', label: 'IBAN', page: 2, boxes: [box, box], derived: false, pinned: false }
		]);
	});
});

describe('the persons a document names', () => {
	it('says how surely and by what', () => {
		expect(strengthLabel('hard')).toBe(m.facts_person_hard());
		expect(strengthLabel('weak')).toBe(m.facts_person_weak());
		expect(['tax_id', 'birth_date', 'alias', 'name'].map(evidenceLabel)).toEqual([
			m.identifier_kind_tax_id(),
			m.facts_person_birth_date(),
			m.facts_person_alias(),
			m.facts_person_name()
		]);
	});
});

describe('the kinds of facts', () => {
	it('are those the API names, and no more', () => {
		const kinds = (
			openapi as unknown as {
				components: { schemas: { IdentifierKind: { enum: string[] } } };
			}
		).components.schemas.IdentifierKind.enum;
		expect(kinds.every(isKind)).toBe(true);
		expect(isKind('vat_id')).toBe(false);
	});
});

describe('the label of a kind of evidence', () => {
	it('keeps a kind this UI does not know as written', () => {
		expect(evidenceLabel('vehicle_id')).toBe('vehicle_id');
	});
});

describe('the holder of a number', () => {
	it('is told with the name the document gives', () => {
		expect(holderLabel({ kind: 'third_party', name: 'Stadtwerke', source: 'rule' })).toBe(
			m.facts_holder_named({
				holder: m.fact_holder_third_party(),
				name: 'Stadtwerke',
				source: m.fact_holder_source_rule()
			})
		);
		expect(holderLabel({ kind: 'recipient', name: null, source: 'model' })).toBe(
			m.facts_holder({ holder: m.fact_holder_recipient(), source: m.fact_holder_source_model() })
		);
		expect(holderLabel({ kind: 'sender', name: null, source: 'rule' })).toBe(
			m.facts_holder({ holder: m.fact_holder_sender(), source: m.fact_holder_source_rule() })
		);
	});
});

describe('the counts of the facts', () => {
	it('leave out what a person rejected', () => {
		const rejected = {
			...FACTS,
			identifiers: FACTS.identifiers.map((item) => ({ ...item, state: 'rejected' as const }))
		};
		// The names of the contact stay.
		const names = grouped(FACTS).own.filter((entry) => !('kind' in entry)).length;
		expect(factCounts(rejected)).toMatchObject({ evidence: names, unknown: 0 });
	});
});

describe('a fact of the filter', () => {
	it('names the value by its reference and what it does not know as written', async () => {
		expect(parseFactFilter('letter_date:AbC-_9')).toEqual({ kind: 'letter_date', ref: 'AbC-_9' });
		expect(parseFactFilter('invoice_number')).toEqual({ kind: 'invoice_number', ref: null });
		// An old link's role is left out.
		expect(parseFactFilter('invoice_number::refers')).toEqual({
			kind: 'invoice_number',
			ref: null
		});
		expect(factFilterLabel('bogus:AbC')).toBe('bogus');
		expect(factFilterLabel('invoice_number')).toBe(kindLabel('invoice_number'));
		await knowRef('invoice_number', 'AbC', 'R1001');
		expect(factFilterLabel('invoice_number:AbC')).toBe(`${kindLabel('invoice_number')} R1001`);
		await knowRef('iban', 'DeF', 'DE89370400440532013000');
		expect(factFilterLabel('iban:DeF')).toBe(`${kindLabel('iban')} DE89 3704 0044 0532 0130 00`);
	});

	it('stands for a value with "…" while the API is asked, and by the kind once it refuses', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/identifiers/refs/invoice_number/gone': () => problem(422) })
		);
		expect(factFilterLabel('invoice_number:gone')).toBe(`${kindLabel('invoice_number')} …`);
		await waitFor(() =>
			expect(factFilterLabel('invoice_number:gone')).toBe(kindLabel('invoice_number'))
		);
	});

	// What every object has is no kind.
	it.each([
		'__proto__',
		'__defineGetter__',
		'valueOf',
		'toString',
		'constructor',
		'hasOwnProperty'
	])('names %s as written, as any kind it does not know', (name) => {
		expect(factFilterLabel(name)).toBe(name);
		expect(factFilterLabel(`${name}:AbC`)).toBe(name);
	});
});
