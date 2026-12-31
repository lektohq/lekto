import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { logEntry } from '#lib/testing/pipeline.ts';
import { signIn } from '#lib/testing/session.ts';
import { formatDate, formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { named, neighbourList, SIGNAL_NODES, signalSummary } from '#lib/signals.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

type LogEntry = components['schemas']['LogEntry'];

const UTILITY = '0199a6c4-0000-7000-8000-0000000000c1';
const INVOICE = '0199a6c4-0000-7000-8000-0000000000e1';
const lookup = lookupOf({
	contacts: [{ id: UTILITY, name: 'Stadtwerke' }],
	documentTypes: [{ id: INVOICE, name: 'Rechnung' }],
	tags: [],
	spaces: [],
	users: []
});

const entry = (node: LogEntry['node'], output: LogEntry['output'], input: LogEntry['input'] = {}) =>
	logEntry(node, 1, { input, output });

const texts = (rows: ReturnType<typeof signalSummary>) =>
	rows.map((row) => [row.label, row.items.map((item) => item.text)]);

describe('signalSummary', () => {
	it('shows what Lekto computed for template fields, and why', () => {
		const computed = logEntry('fields', 1, {
			model_version: 'fields:template',
			input: { cause: 'change', changed: ['document_date'] },
			output: {
				values: { 'field:due': '2026-11-25', 'field:open': null },
				empty: {
					'field:open': {
						code: 'template_field_missing',
						params: { field: 'Offen', value: 'related.rechnung' },
						subject: null,
						field: null,
						rule: null
					}
				}
			}
		});
		const fields = [
			{ id: 'due', name: 'Zahlbar bis', data_type: 'date' },
			{ id: 'open', name: 'Offen', data_type: 'amount' }
		] as unknown as typeof lookup.fields;
		const rows = texts(signalSummary(computed, { ...lookup, fields }));
		expect(rows).toEqual([
			[m.computed_cause_label(), [m.computed_cause_change({ what: m.field_date() })]],
			['Zahlbar bis', [formatDate('2026-11-25')]],
			['Offen', [m.computed_missing({ value: 'related.rechnung' })]]
		]);
	});

	it.each(SIGNAL_NODES)('tells why %s abstained', (node) => {
		const rows = signalSummary(entry(node, { abstained: 'no model' }), lookup);
		expect(texts(rows)).toEqual([[m.signal_abstained(), ['no model']]]);
	});

	it('shows the language model’s proposal', () => {
		const proposal = {
			sender: { value: 'Muster Stadtwerke GmbH', evidence: null },
			recipient: null,
			document_type: null,
			new_document_type: 'Abschlag',
			document_date: { value: '31.03.2026', evidence: null },
			title: 'Strom März',
			language: 'de'
		};
		const rows = texts(signalSummary(entry('signal_llm', { proposal }), lookup));
		expect(rows).toEqual([
			[m.signal_sender(), ['Muster Stadtwerke GmbH']],
			[m.signal_recipient(), [m.signal_none()]],
			[m.field_document_type(), [`Abschlag (${m.candidate_new()})`]],
			[m.field_date(), ['31.03.2026']],
			[m.field_title(), ['Strom März']],
			[m.signal_language(), ['de']]
		]);
	});

	it('names the facts, and leaves to the details what they draw', () => {
		// The OCR, the classifier and the similar documents draw their details (`StepDetails`).
		for (const [node, output] of [
			['ocr', { readings: [{ page: 1, words: 224, unsure: 23 }] }],
			['signal_classifier', { contacts: [[UTILITY, 0.91]], document_types: [[INVOICE, 0.5]] }],
			['signal_neighbours', { neighbours: [{ document_id: 'd1', contact_id: UTILITY }] }]
		] as const) {
			expect(signalSummary(entry(node, output), lookup)).toEqual([]);
		}

		const facts = signalSummary(
			entry('signal_facts', {
				named: [{ contact_id: UTILITY, name: 'Stadtwerke', alias: false }],
				identifiers: [{ contact_id: UTILITY, kind: 'iban', value: 'DE89' }],
				unknown_identifiers: []
			}),
			lookup
		);
		expect(texts(facts)).toEqual([
			[m.signal_named(), ['Stadtwerke']],
			[m.signal_identifiers(), [`${m.identifier_kind_iban()} DE89: Stadtwerke`]],
			[m.signal_unknown_identifiers(), [m.signal_none()]]
		]);
		expect(signalSummary(entry('judge', {}), lookup)).toEqual([]);
	});
});

describe('neighbourList', () => {
	it('keeps the similarity it draws between nought and one', () => {
		const neighbours = [{ score: 1.0000002 }, { score: 0.912 }, { score: -0.04 }];
		expect(neighbourList({ neighbours }, lookup).map((item) => item.similarity)).toEqual([
			1, 0.912, 0
		]);
	});
});

describe('the topic in the signals', () => {
	const TOPIC = '0199a6c4-0000-7000-8000-0000000000b1';
	const topics = lookupOf({
		...lookup,
		tags: [{ id: TOPIC, name: 'Arbeit', path: ['Arbeit'], scope: 'topic' }]
	});

	it('shows the topic the model named', () => {
		const proposal = { sender: { value: null, evidence: null }, topic: 'Arbeit' };
		const llm = texts(signalSummary(entry('signal_llm', { proposal }), topics));
		expect(llm).toContainEqual([m.field_topic(), ['Arbeit']]);
	});

	it('names the topic an identifier stands at, beside its contact', () => {
		const iban = { contact_id: UTILITY, kind: 'iban', value: 'DE89' };
		const identifiers = [{ ...iban, topic_id: TOPIC }, iban];
		const facts = texts(signalSummary(entry('signal_facts', { identifiers }), topics));
		const names = { identifier: `${m.identifier_kind_iban()} DE89`, contact: 'Stadtwerke' };
		expect(facts).toContainEqual([
			m.signal_identifiers(),
			[m.signal_identifier_at_topic({ ...names, topic: 'Arbeit' }), m.signal_identifier_at(names)]
		]);
	});
});

describe('the labels in the fields node', () => {
	const GROSS = '0199a6c4-0000-7000-8000-0000000000f1';
	const NUMBER = '0199a6c4-0000-7000-8000-0000000000f2';
	const fields = lookupOf({
		...lookup,
		fields: [
			{ id: GROSS, name: 'Bruttolohn' },
			{ id: NUMBER, name: 'Personalnummer' }
		]
	});
	const check = (field: string, label: unknown) => ({ field: `field:${field}`, label });

	it('tells for each value whether it stands by its label', () => {
		const output = {
			fields: [
				check(GROSS, { text: 'Gesamtbrutto', outcome: 'beside' }),
				check(NUMBER, { text: 'Pers.-Nr.', outcome: 'unknown' }),
				{ field: 'title', label: null }
			]
		};
		const rows = signalSummary(entry('fields', output), fields);
		expect(texts(rows)).toEqual([
			['Bruttolohn', [m.log_label_beside({ label: 'Gesamtbrutto' })]],
			['Personalnummer', [m.log_label_unknown({ label: 'Pers.-Nr.' })]]
		]);
	});

	it('names each outcome, and a label the model did not give', () => {
		const said = (label: unknown) =>
			texts(signalSummary(entry('fields', { fields: [check(GROSS, label)] }), fields))[0][1];
		expect(said({ text: 'Gesamtbrutto', outcome: 'apart' })).toEqual([
			m.log_label_apart({ label: 'Gesamtbrutto' })
		]);
		expect(said({ text: 'Brutto', outcome: 'label_missing' })).toEqual([
			m.log_label_missing({ label: 'Brutto' })
		]);
		expect(said({ text: null, outcome: 'no_label' })).toEqual([m.log_label_none()]);
	});

	it('shows nothing for checks from before labels, nor for another node', () => {
		const output = { fields: [{ field: `field:${GROSS}` }] };
		expect(signalSummary(entry('fields', output), fields)).toEqual([]);
		expect(signalSummary(entry('fields', {}), fields)).toEqual([]);
		expect(signalSummary(entry('judge', output), fields)).toEqual([]);
	});
});

describe('the space in the signals and the rules', () => {
	beforeEach(() => signIn('user', { id: '0199a6c4-0000-7000-8000-000000000001' }));
	afterEach(() => session.clear());

	const ME = '0199a6c4-0000-7000-8000-000000000001';
	const ERIKA = '0199a6c4-0000-7000-8000-000000000002';
	const MINE = '0199a6c4-0000-7000-8000-0000000000d1';
	const HOUSE = '0199a6c4-0000-7000-8000-0000000000d2';
	const ERIKAS = '0199a6c4-0000-7000-8000-0000000000d3';
	const spaces = lookupOf({
		...lookup,
		spaces: [
			{ id: MINE, name: 'Personal', personal_of: ME, role: 'edit', members: [] },
			{ id: HOUSE, name: 'Haushalt', personal_of: null, role: 'edit', members: [] }
		],
		users: [
			{ id: ME, username: 'john', role: 'user', personal_space_id: MINE },
			{ id: ERIKA, username: 'erika', role: 'user', personal_space_id: ERIKAS }
		]
	});
	/** An entry of the rules: what set them off, and what they did. */
	const ruled = (input: LogEntry['input'], output: LogEntry['output'] = {}) =>
		entry('apply_rules', output, input);

	it('names the spaces of the model and of the similar documents', () => {
		const llm = texts(signalSummary(entry('signal_llm', { proposal: { space: HOUSE } }), spaces));
		expect(llm).toContainEqual([m.field_space(), ['Haushalt']]);
		const [similar] = neighbourList(
			{ neighbours: [{ document_id: 'd1', contact_id: UTILITY, space_id: HOUSE }] },
			spaces
		);
		expect(similar.parts).toEqual(['Stadtwerke', 'Haushalt']);
		// Erika's personal space, which the caller is no member of, by her name.
		expect(named(ERIKAS, spaces)).toBe('erika');
	});

	it('shows the spaces a document went through, and the rules of a space it arrived in', () => {
		const chain = signalSummary(ruled({ trigger: 'ingest' }, { spaces: [MINE, HOUSE] }), spaces);
		expect(texts(chain)).toEqual([[m.log_rules_chain(), [`${m.space_personal()} → Haushalt`]]]);
		const arrived = signalSummary(
			ruled(
				{ trigger: 'ingest', space_id: HOUSE },
				{ problem: 'rules move it back and forth: Haushalt → Persönlich → Haushalt' }
			),
			spaces
		);
		expect(texts(arrived)).toEqual([
			[m.log_rules_arrived(), ['Haushalt']],
			[m.log_rules_problem(), ['rules move it back and forth: Haushalt → Persönlich → Haushalt']]
		]);
		expect(signalSummary(ruled({ trigger: 'change' }), spaces)).toEqual([]);
	});

	it('names the dates the rules by date reached, for the rules that took effect', () => {
		const dates = signalSummary(
			ruled(
				{
					trigger: 'date',
					dates: [
						{ rule_id: 'r1', day: '2026-12-27', reached: '2026-12-13' },
						{ rule_id: 'r2', day: '2026-12-13', reached: '2026-12-13' },
						{ rule_id: 'r3', day: '2026-12-01', reached: '2026-12-13' }
					]
				},
				{
					rules: [
						{ rule_id: 'r1', name: 'Invoice due' },
						{ rule_id: 'r2', name: 'Contract ends' }
					]
				}
			),
			spaces
		);
		expect(texts(dates)).toEqual([
			[
				m.log_rules_date(),
				[
					m.log_rules_date_shifted({
						rule: 'Invoice due',
						day: formatDate('2026-12-27'),
						reached: formatDate('2026-12-13')
					}),
					m.log_rules_date_item({ rule: 'Contract ends', day: formatDate('2026-12-13') })
				]
			]
		]);
	});

	it('names whom the rules notified and skipped, or that they go once it is filed', () => {
		const notice = { rule_id: 'r1', name: 'Invoice due', title: 'Pay', text: 'Soon' };
		const sent = signalSummary(
			ruled(
				{ trigger: 'change' },
				{
					notices: [
						{ ...notice, to: [ERIKA, ME], skipped: ['gone'] },
						{ ...notice, name: 'Contract ends', to: [], skipped: [] }
					]
				}
			),
			spaces
		);
		expect(texts(sent)).toEqual([
			[
				m.log_notified({ rule: 'Invoice due' }),
				[formatList(['erika', 'john']), m.log_notified_skipped({ names: m.space_named_someone() })]
			],
			[m.log_notified({ rule: 'Contract ends' }), [m.log_notified_nobody()]]
		]);
		// In processing they wait for the filing, whose entry then names them.
		const waiting = signalSummary(entry('apply_rules', { notices: [notice] }), spaces);
		expect(texts(waiting)).toEqual([
			[m.log_notified({ rule: 'Invoice due' }), [m.log_notified_later()]]
		]);
		const filed = signalSummary(entry('file', { notices: [{ ...notice, to: [ERIKA] }] }), spaces);
		expect(texts(filed)).toEqual([[m.log_notified({ rule: 'Invoice due' }), ['erika']]]);
	});

	it('names the persons the facts found and the judge weighed, and who would not see it', () => {
		const facts = signalSummary(
			entry('signal_facts', { persons: [{ user_id: ERIKA, strength: 'hard' }] }),
			spaces
		);
		expect(texts(facts).at(-1)).toEqual([
			m.facts_persons(),
			[m.signal_person_hard({ name: 'erika' })]
		]);
		const judged = signalSummary(
			entry('judge', {
				fields: [{ field: 'space', outcome: 'ok', unseen_by: [ERIKA, 'someone'] }],
				persons: [{ user_id: ERIKA, strength: 'medium' }]
			}),
			spaces
		);
		expect(texts(judged)).toEqual([
			[m.facts_persons(), [m.signal_person_medium({ name: 'erika' })]],
			[m.log_space_unseen(), ['erika', m.space_named_someone()]]
		]);
		// Without a space check the judge's entry has nothing of its own to show.
		expect(signalSummary(entry('judge', { fields: [{ field: 'contact' }] }), spaces)).toEqual([]);
	});

	it('tells what each step of a rule did', () => {
		const output = {
			rules: [{ rule_id: 'r1', name: 'Invoices' }],
			steps: [
				{
					rule_id: 'r1',
					steps: [
						{
							step: 0,
							type: 'ask_webhook',
							name: 'flow',
							status: 'answered',
							producer: 'node-red',
							answer: { paid: true }
						},
						{ step: 1, type: 'condition', holds: false }
					]
				}
			]
		};
		expect(texts(signalSummary(entry('apply_rules', output), lookup))).toEqual([
			[
				m.log_rules_steps({ rule: 'Invoices' }),
				[
					m.log_step_answered_by({ name: 'flow', producer: 'node-red', answer: '{"paid":true}' }),
					m.log_step_fails()
				]
			]
		]);
	});

	it('tells of a question without an answer whether it waits, is asked or stays without one', () => {
		const reason = { code: 'task_no_answer', params: { webhook: 'Buchhaltung' } };
		const said = (step: object) => {
			const steps = [{ rule_id: 'r1', steps: [{ type: 'ask_webhook', name: 'flow', ...step }] }];
			return texts(signalSummary(entry('apply_rules', { steps }), lookup))[0][1];
		};
		const name = 'flow';
		const missing = { name, reason: m.reason_task_no_answer({ webhook: 'Buchhaltung' }) };
		expect(said({ status: 'open' })).toEqual([m.log_step_waiting({ name })]);
		expect(said({ status: 'queued' })).toEqual([m.log_step_waiting({ name })]);
		expect(said({ status: 'asking' })).toEqual([m.log_step_asking({ name })]);
		expect(said({ status: 'expired', reason })).toEqual([m.log_step_no_answer(missing)]);
		expect(said({ status: 'expired', reason, reported: true })).toEqual([
			m.log_step_reported(missing)
		]);
	});

	it('shortens a long answer of a webhook, and shows that it does', () => {
		const step = { step: 0, type: 'ask_webhook', name: 'flow', status: 'answered' };
		const output = { steps: [{ rule_id: 'r1', steps: [{ ...step, answer: 'x'.repeat(300) }] }] };
		expect(texts(signalSummary(entry('apply_rules', output), lookup))).toEqual([
			[
				m.log_rules_steps({ rule: m.rule_unknown() }),
				[m.log_step_answered({ name: 'flow', answer: `"${'x'.repeat(198)}…` })]
			]
		]);
	});
});
