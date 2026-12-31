import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { neighbourList, pageBars } from '#lib/signals.ts';
import {
	classifierRanks,
	classifierThresholds,
	drawsDetails,
	drawsFacts,
	factsOf,
	ocrNotes,
	pageCharacters
} from '#lib/step-details.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { logEntry } from '#lib/testing/pipeline.ts';

type LogEntry = components['schemas']['LogEntry'];
type Node = LogEntry['node'];

const BAKERY = '0199a6c4-0000-7000-8000-0000000000c1';
const MUSTERVEREIN = '0199a6c4-0000-7000-8000-0000000000c2';
const PAYSLIP = '0199a6c4-0000-7000-8000-0000000000e1';
const ERIKA = '0199a6c4-0000-7000-8000-0000000000a1';
const TOPIC = '0199a6c4-0000-7000-8000-0000000000b1';
const lookup = lookupOf({
	contacts: [
		{ id: BAKERY, name: 'Muster Bäckerei' },
		{ id: MUSTERVEREIN, name: 'Jugendverein Muster e.V.' }
	],
	documentTypes: [{ id: PAYSLIP, name: 'Lohnabrechnung' }],
	tags: [],
	spaces: [],
	users: [{ id: ERIKA, username: 'erika', display_name: 'Jane Doe' }]
});

const entry = (node: Node, output: Record<string, unknown>) => logEntry(node, 1, { output });

describe('step details', () => {
	it('draws the steps a picture tells better, not a signal that abstained', () => {
		expect(drawsDetails(entry('ocr', {}))).toBe(true);
		expect(drawsDetails(entry('signal_classifier', { contacts: [] }))).toBe(true);
		expect(drawsDetails(entry('signal_classifier', { abstained: 'no model is trained yet' }))).toBe(
			false
		);
		expect(drawsDetails(entry('signal_llm', {}))).toBe(false);
		expect(drawsDetails(entry('signal_facts', {}))).toBe(false);
		expect(drawsFacts(entry('signal_facts', {}))).toBe(true);
		expect(drawsFacts(entry('signal_facts', { abstained: 'no text' }))).toBe(false);
	});

	it('tells how well each page was read, with the log line of the page', () => {
		const bars = pageBars({
			readings: [
				{ page: 1, words: 200, unsure: 10 },
				{ page: 2, words: 400, unsure: 72, content: 300, content_unsure: 60 }
			]
		});
		expect(bars.map((bar) => [bar.page, bar.words, bar.label])).toEqual([
			[1, 200, '5%'],
			[2, 400, '18%']
		]);
		expect(bars[1].text).toBe(
			m.log_reading_page_content({
				page: '2',
				unsure: '18%',
				words: '400',
				content_unsure: '20%',
				content: '300'
			})
		);
	});

	it('notes what the text recognition did beside reading', () => {
		expect(ocrNotes({ pdfa: true })).toEqual([]);
		expect(
			ocrNotes({ pdfa: false, rgb: true, read_again: true, vision: { model: 'qwen-vl', calls: 3 } })
		).toEqual([
			m.details_not_pdfa(),
			m.details_rgb(),
			m.details_read_again(),
			m.details_vision({ model: 'qwen-vl', count: '3' })
		]);
		expect(ocrNotes({ vision: { model: 'qwen-vl', calls: 1 } })).toEqual([
			m.details_vision_one({ model: 'qwen-vl' })
		]);
	});

	it('counts the characters of each page of the text', () => {
		expect(pageCharacters('first page\n\f\nsecond\n\f\nthird')).toEqual([10, 6, 5]);
		expect(pageCharacters('one page only')).toEqual([13]);
	});

	it("takes the classifier's threshold from the verdict and draws its classes against it", () => {
		const verdict = entry('judge', {
			fields: [
				{
					field: 'contact',
					candidates: [
						{ sources: [{ signal: 'signal_llm', names: true }] },
						{ sources: [{ signal: 'signal_classifier', score: 0.52, threshold: 0.8 }] }
					]
				},
				{ field: 'date', candidates: [] }
			]
		});
		const thresholds = classifierThresholds(verdict);
		expect(thresholds).toEqual({ contacts: 0.8 });
		expect(classifierThresholds(undefined)).toEqual({});
		const groups = classifierRanks(
			{
				contacts: [
					[MUSTERVEREIN, 0.52],
					[BAKERY, 0.31]
				],
				document_types: [[PAYSLIP, 0.91]],
				topics: []
			},
			lookup,
			thresholds
		);
		expect(groups.map((group) => [group.kind, group.threshold])).toEqual([
			['contacts', 0.8],
			['document_types', null],
			['topics', null]
		]);
		expect(groups[0].ranks).toEqual([
			{ name: 'Jugendverein Muster e.V.', share: 0.52, label: '52%' },
			{ name: 'Muster Bäckerei', share: 0.31, label: '31%' }
		]);
	});

	it('names each kind of class, and draws no share past the whole bar', () => {
		const groups = classifierRanks(
			{ contacts: [[BAKERY, 1.0000002]], document_types: [], topics: [], spaces: [] },
			lookup
		);
		expect(groups.map((group) => group.label)).toEqual([
			m.signal_contacts(),
			m.signal_document_types(),
			m.signal_topics(),
			m.signal_spaces()
		]);
		expect(groups[0].ranks).toEqual([{ name: 'Muster Bäckerei', share: 1, label: '100%' }]);
	});

	it('lists the similar documents with what they carry and how similar they are', () => {
		const neighbours = neighbourList(
			{
				neighbours: [
					{ document_id: 'd-1', score: 0.912, contact_id: MUSTERVEREIN, document_type_id: PAYSLIP },
					{ document_id: 'd-2' }
				]
			},
			lookup
		);
		expect(neighbours[0]).toEqual({
			title: m.signal_document({ number: 1 }),
			id: 'd-1',
			parts: ['Jugendverein Muster e.V.', 'Lohnabrechnung'],
			about: 'Jugendverein Muster e.V. · Lohnabrechnung',
			similarity: 0.912,
			label: '0.91'
		});
		expect(neighbours[1].similarity).toBeNull();
	});

	it('tells what the text names: contacts, identifiers with their contact, persons in brackets', () => {
		const facts = factsOf(
			{
				named: [{ name: 'Muster Bäckerei' }, { name: 'Muster Bank' }],
				identifiers: [{ kind: 'personnel_number', value: '12345', contact_id: BAKERY }],
				// As the API keeps it; shown as printed.
				unknown_identifiers: [{ kind: 'iban', value: 'DE89370400440532013000' }],
				persons: [{ user_id: ERIKA, strength: 'weak' }]
			},
			lookup
		);
		expect(facts.named).toEqual(['Muster Bäckerei', 'Muster Bank']);
		expect(facts.identifiers).toHaveLength(1);
		expect(facts.identifiers[0]).toMatch(/12345 → Muster Bäckerei$/);
		expect(facts.unknown[0]).toMatch(/DE89 3704 0044 0532 0130 00$/);
		expect(facts.persons).toEqual([m.signal_person_weak({ name: 'Jane Doe' })]);
	});

	it('names the topic an identifier stands at beside its contact', () => {
		const topics = lookupOf({
			...lookup,
			tags: [{ id: TOPIC, name: 'Arbeit', path: ['Arbeit'], scope: 'topic' }]
		});
		const found = { kind: 'personnel_number', value: '12345', contact_id: BAKERY, topic_id: TOPIC };
		expect(factsOf({ identifiers: [found] }, topics).identifiers).toEqual([
			m.details_identifier_topic({
				identifier: `${m.identifier_kind_personnel_number()} 12345`,
				contact: 'Muster Bäckerei',
				topic: 'Arbeit'
			})
		]);
	});
});
