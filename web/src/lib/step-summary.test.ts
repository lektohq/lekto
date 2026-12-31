import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatList, formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Node, NodeState } from '#lib/pipeline.ts';
import { byPerson } from './runs.ts';
import { actorOf, confirmationOf, stepSummary } from './step-summary.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { logEntry, nodeState, confirmedEntry } from '#lib/testing/pipeline.ts';

type LogEntry = components['schemas']['LogEntry'];

const MUSTERVEREIN = '0199a6c4-0000-7000-8000-0000000000c1';
const BAKERY = '0199a6c4-0000-7000-8000-0000000000c2';
const PAYSLIP = '0199a6c4-0000-7000-8000-0000000000e1';
const HOME = '0199a6c4-0000-7000-8000-0000000000a1';
const HOUSE = '0199a6c4-0000-7000-8000-0000000000a2';
const ERIKA = '0199a6c4-0000-7000-8000-0000000000b1';
const lookup = lookupOf({
	contacts: [
		{ id: MUSTERVEREIN, name: 'Jugendverein Muster e.V.' },
		{ id: BAKERY, name: 'Muster Bäckerei' }
	],
	documentTypes: [{ id: PAYSLIP, name: 'Lohnabrechnung' }],
	tags: [],
	fields: [],
	spaces: [
		{ id: HOME, name: 'John', personal_of: null, members: [] },
		{ id: HOUSE, name: 'Haushalt', personal_of: null, members: [] }
	],
	users: [{ id: ERIKA, username: 'erika', display_name: 'Jane Doe', personal_space_id: null }]
});

function entry(
	node: Node,
	output: Record<string, unknown>,
	extra: Partial<LogEntry> = {}
): LogEntry {
	return logEntry(node, 1, { model_version: 'model', output, duration_ms: 4000, ...extra });
}

const summary = (node: Node, output: Record<string, unknown>, extra: Partial<LogEntry> = {}) =>
	stepSummary(node, nodeState(node), entry(node, output, extra), 'completed', lookup);

describe('stepSummary', () => {
	it('tells when the document was received', () => {
		const started_at = '2026-10-14T08:49:01Z';
		expect(summary('receive', {}, { started_at })).toBe(formatMoment(started_at));
	});

	it('tells what the reading found', () => {
		expect(summary('ocr', { pages: 7, pdfa: true, rgb: true })).toBe(
			[m.summary_pages_read({ count: '7' }), m.summary_pdfa(), m.summary_rgb()].join(' · ')
		);
		expect(summary('ocr', { pages: 1, pdfa: false, vision: { model: 'v' } })).toBe(
			[m.summary_pages_read_one(), m.summary_read_by_vision(), m.summary_not_pdfa()].join(' · ')
		);
		expect(summary('pages', { pages: 7 })).toBe(m.summary_page_images({ count: '7' }));
		expect(summary('parse', { characters: 14236 })).toBe(m.summary_characters({ count: '14,236' }));
	});

	it('tells the separator sheets a stack was split at', () => {
		expect(summary('separate', {})).toBeNull();
		expect(summary('separate', { not_looked: 'part' })).toBe(m.summary_not_looked_part());
		expect(summary('separate', { not_looked: 'new_version' })).toBe(
			m.summary_not_looked_new_version()
		);
		expect(summary('separate', { not_looked: 'too_long', pages: 412, max: 200 })).toBe(
			m.summary_not_looked_too_long({ max: '200' })
		);
		expect(summary('separate', { not_looked: 'unknown' })).toBeNull();
		expect(summary('separate', { sheets: [], pages: 3 })).toBe(m.summary_no_separator());
		expect(summary('separate', { sheets: [4, 8], pages: 10, parts: 3 })).toBe(
			`${m.summary_sheets({ count: '2', pages: '4 and 8' })}: ${m.summary_parts({ count: '3' })}`
		);
		expect(summary('separate', { sheets: [1, 2], pages: 2 })).toBe(
			m.summary_sheets({ count: '2', pages: '1 and 2' })
		);
		expect(summary('separate', { sheets: [1], pages: 4, parts: 1 })).toBe(
			`${m.summary_sheets_one({ pages: '1' })}: ${m.summary_parts_one()}`
		);
	});

	it('tells how many relations were set and suggested', () => {
		expect(summary('relate', { relations: [] })).toBe(m.summary_relations_none());
		const relations = [{ state: 'set' }, { state: 'suggested' }, { state: 'set' }];
		expect(summary('relate', { relations })).toBe(
			m.summary_relations({ set: '2', suggested: '1' })
		);
	});

	it('tells what the signals proposed', () => {
		const proposal = {
			sender: { value: 'Muster Bäckerei' },
			recipient: 'Jane Doe',
			document_type: 'Lohnabrechnung'
		};
		expect(summary('signal_llm', { proposal })).toBe(
			`${m.summary_from_to({ sender: 'Muster Bäckerei', recipient: 'Jane Doe' })} · Lohnabrechnung`
		);
		expect(
			summary('signal_classifier', {
				contacts: [
					[MUSTERVEREIN, 0.52],
					[BAKERY, 0.31]
				],
				document_types: [[PAYSLIP, 0.91]]
			})
		).toBe('Jugendverein Muster e.V. 52% · Lohnabrechnung 91%');
		const neighbours = [MUSTERVEREIN, MUSTERVEREIN, BAKERY, MUSTERVEREIN, MUSTERVEREIN].map(
			(contact) => ({ contact_id: contact })
		);
		expect(summary('signal_neighbours', { neighbours })).toBe(
			m.summary_neighbours_most({
				documents: m.summary_neighbours({ count: '5' }),
				share: '4',
				contact: 'Jugendverein Muster e.V.'
			})
		);
		// A contact one document alone has says nothing of the others.
		const apart = [MUSTERVEREIN, BAKERY, null].map((contact_id) => ({ contact_id }));
		expect(summary('signal_neighbours', { neighbours: apart })).toBe(
			m.summary_neighbours({ count: '3' })
		);
		expect(summary('signal_neighbours', { neighbours: [] })).toBe(m.summary_neighbours_none());
		expect(
			summary('signal_facts', {
				identifiers: [{ kind: 'personnel_number', value: '12345', contact_id: BAKERY }],
				persons: [{ user_id: ERIKA, strength: 'hard' }]
			})
		).toContain('Muster Bäckerei');
		expect(summary('signal_classifier', { abstained: 'too few documents' })).toBe(
			`${m.signal_abstained()}: too few documents`
		);
	});

	it('tells what the verdict left open and who would not see it', () => {
		const fields = [
			{ field: 'contact', outcome: 'ok', value: BAKERY },
			{ field: 'space', outcome: 'uncertain', unseen_by: [ERIKA] }
		];
		const unsure: NodeState = { ...nodeState('judge'), outcome: 'uncertain' };
		const judged = entry('judge', { fields }, { outcome: 'uncertain' });
		const unseen = m.summary_unseen_one({ name: 'Jane Doe' });
		expect(stepSummary('judge', unsure, judged, 'review', lookup)).toBe(
			[m.summary_open({ fields: m.field_space() }), unseen].join(' · ')
		);
		// In a run that does not wait for a person, it was uncertain; open it is not.
		expect(stepSummary('judge', unsure, judged, 'completed', lookup)).toBe(
			[m.summary_unsure({ fields: m.field_space() }), unseen].join(' · ')
		);
		const both = entry(
			'judge',
			{ fields: [{ field: 'space', outcome: 'uncertain', unseen_by: [ERIKA, 'someone'] }] },
			{ outcome: 'uncertain' }
		);
		expect(stepSummary('judge', unsure, both, 'review', lookup)).toContain(
			m.summary_unseen({ names: formatList(['Jane Doe', m.space_named_someone()]) })
		);
		expect(
			summary('judge', {
				fields: [
					{ field: 'contact', outcome: 'ok', value: BAKERY },
					{ field: 'document_type', outcome: 'ok', value: PAYSLIP }
				]
			})
		).toBe('Muster Bäckerei · Lohnabrechnung');
		expect(summary('judge', {}, { model_version: 'person' })).toBe(m.summary_person());
	});

	it('tells who settled what a step left uncertain or failed', () => {
		const confirmed = (before: LogEntry['outcome'], token: string | null = null) =>
			stepSummary(
				'judge',
				nodeState('judge'),
				confirmedEntry('judge', 1, before, ERIKA, {}, token),
				'completed',
				lookup
			);
		expect(confirmed('uncertain')).toBe(m.summary_overruled_confirmed({ name: 'Jane Doe' }));
		expect(confirmed('failed')).toBe(m.summary_overruled_decided({ name: 'Jane Doe' }));
		// The rules filed the document where the verdict suggested: no longer open.
		const fields = [{ field: 'space', outcome: 'uncertain', unseen_by: [ERIKA] }];
		expect(summary('judge', { fields }, { outcome: 'uncertain' })).toBe(
			m.summary_overruled_settled()
		);
		expect(confirmationOf(confirmedEntry('judge', 1, 'ok', ERIKA))).toBeNull();
		expect(confirmationOf(confirmedEntry('judge', 1, 'failed', ERIKA))).toEqual({
			by: ERIKA,
			via: null,
			before: 'failed'
		});
		// Through an API token: the token stands after the name.
		expect(confirmed('uncertain', 'Claude')).toBe(
			m.summary_overruled_confirmed({
				name: m.by_token({ name: 'Jane Doe', token: 'Claude' })
			})
		);
	});

	it('names who set off an entry outside processing, with the token', () => {
		const change = (by: string | null, token: string | null = null) =>
			actorOf(entry('apply_rules', {}, { model_version: 'rules:change', by, via_token: token }));
		expect(change(ERIKA)).toEqual({ by: ERIKA, via: null });
		expect(change(ERIKA, 'Claude')).toEqual({ by: ERIKA, via: 'Claude' });
		expect(change(null)).toBeNull();
		// Who confirmed a step stands in the sentence on it (`confirmationOf`).
		expect(actorOf(confirmedEntry('judge', 1, 'uncertain', ERIKA))).toBeNull();
	});

	it('counts the fields read and the rules that took effect', () => {
		const read = { field: 'field:a', outcome: 'ok', value: '12345' };
		const title = { field: 'title', outcome: 'ok', value: 'Lohnabrechnung' };
		expect(summary('fields', { fields: [read, read, title] })).toBe(
			m.summary_fields_read({ count: '2' })
		);
		// A field the document shows no value for is not read.
		expect(summary('fields', { fields: [read, { ...read, value: null }] })).toBe(
			m.summary_fields_partly({ read: '1', count: '2' })
		);
		expect(summary('fields', { fields: [title] })).toBe(m.summary_fields_none());
		expect(
			summary(
				'apply_rules',
				{ rules: [{ name: 'Lohn' }] },
				{ input: { trigger: 'ingest', space_id: HOME, rules: [{}, {}, {}] } }
			)
		).toBe(
			[
				m.summary_rules_arrived({ space: 'John' }),
				m.summary_rules_matched_one({ count: '3' })
			].join(' · ')
		);
		// One rule looked at is named in the singular, never "keine von 1 Regeln".
		expect(
			summary(
				'apply_rules',
				{ rules: [] },
				{ input: { trigger: 'ingest', space_id: HOME, rules: [{}] } }
			)
		).toBe([m.summary_rules_arrived({ space: 'John' }), m.summary_rules_none_one()].join(' · '));
		expect(
			summary(
				'apply_rules',
				{ rules: [] },
				{ input: { trigger: 'ingest', space_id: HOME, rules: [{}, {}] } }
			)
		).toBe(
			[m.summary_rules_arrived({ space: 'John' }), m.summary_rules_none({ count: '2' })].join(' · ')
		);
		// Through several spaces it says them all, not only the one it arrived in.
		expect(
			summary(
				'apply_rules',
				{ rules: [{ name: 'Lohn' }, { name: 'Due' }], spaces: [HOME, HOUSE] },
				{ input: { trigger: 'ingest', space_id: HOUSE, rules: [{}, {}, {}] } }
			)
		).toBe(['John → Haushalt', m.summary_rules_matched({ matched: '2', count: '3' })].join(' · '));
		expect(summary('apply_rules', { problem: 'rules move it back and forth' })).toBe(
			'rules move it back and forth'
		);
		// A rule by date: that a date was reached, not who changed the document.
		expect(
			summary(
				'apply_rules',
				{ rules: [{ name: 'Due' }] },
				{ model_version: 'rules:change', input: { trigger: 'date', rules: [{}, {}] } }
			)
		).toBe([m.summary_rules_date(), m.summary_rules_matched_one({ count: '2' })].join(' · '));
	});

	it('names the change of type after which fields were read and rules ran', () => {
		const input = { trigger: 'type' };
		const read = { field: 'field:a', outcome: 'ok', value: '12345' };
		expect(summary('fields', { fields: [read] }, { input })).toBe(
			[m.summary_type_changed(), m.summary_fields_read_one()].join(' · ')
		);
		expect(
			summary('apply_rules', { rules: [{ name: 'Due' }] }, { input: { ...input, rules: [{}, {}] } })
		).toBe([m.summary_type_changed(), m.summary_rules_matched_one({ count: '2' })].join(' · '));
	});

	it('says nothing while a step has nothing to tell, but a waiting filing why', () => {
		const waiting: NodeState = { ...nodeState('file'), status: 'waiting', outcome: null };
		expect(stepSummary('file', waiting, undefined, 'review', lookup)).toBe(m.summary_file_waits());
		expect(stepSummary('file', waiting, undefined, 'processing', lookup)).toBeNull();
		expect(stepSummary('ocr', null, undefined, 'completed', lookup)).toBeNull();
		const failed = entry('parse', {}, { outcome: 'failed', reason: 'no text recognised' });
		expect(stepSummary('parse', nodeState('parse'), failed, 'failed', lookup)).toBe(
			'no text recognised'
		);
	});

	it('knows the entries of a person or of the source system', () => {
		expect(byPerson(entry('judge', {}, { model_version: 'person:0199' }))).toBe(true);
		expect(byPerson(entry('judge', {}, { model_version: 'imported' }))).toBe(true);
		expect(byPerson(entry('judge', {}, { model_version: 'qwen3:8b' }))).toBe(false);
	});
});
