import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Node } from '#lib/pipeline.ts';
import { changesOf, headlineOf } from './run-summary.ts';
import { householdOf, JOHN, ERIKAS, ERIKA, JOHNS } from '#lib/testing/master-data.ts';
import { graphOf, logEntry, nodeState, stepsAt, confirmedEntry } from '#lib/testing/pipeline.ts';

type LogEntry = components['schemas']['LogEntry'];

const MUSTERVEREIN = 'c-musterverein';
const BAKERY = 'c-bakery';

const lookup = householdOf({
	contacts: [
		{ id: MUSTERVEREIN, name: 'Jugendverein Muster e.V.' },
		{ id: BAKERY, name: 'Muster Bäckerei' }
	],
	documentTypes: []
});

const john = { id: JOHN, admin: false };

const graph = graphOf({
	receive: [],
	ocr: ['receive'],
	signal_llm: ['ocr'],
	judge: ['signal_llm'],
	fields: ['judge'],
	apply_rules: ['fields'],
	file: ['apply_rules']
});
const NODES = graph.map((entry) => entry.node);

function entry(
	node: Node,
	run: number,
	outcome: LogEntry['outcome'] = 'ok',
	output: Record<string, unknown> = {},
	extra: Partial<LogEntry> = {}
): LogEntry {
	return logEntry(node, run, {
		outcome,
		model_version: 'model',
		output,
		started_at: '2026-10-23T09:00:00Z',
		...extra
	});
}

const spaceOpen = {
	fields: [
		{ field: 'contact', outcome: 'ok', confidence: 1, value: BAKERY },
		{
			field: 'space',
			outcome: 'uncertain',
			confidence: 0.6,
			suggestion: ERIKAS,
			unseen_by: []
		}
	],
	persons: [{ user_id: ERIKA, strength: 'hard' }]
};

describe('headlineOf', () => {
	it('tells where a running run is', () => {
		const shown = stepsAt(
			NODES,
			[nodeState('receive', 'ok'), nodeState('ocr', null, 'running')],
			[entry('receive', 1)],
			1,
			'processing'
		);
		const headline = headlineOf(
			{ number: 1, current: true, status: 'processing' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(headline).toMatchObject({ tone: 'running', action: null });
		expect(headline.title).toBe(m.run_running_at({ run: 1, steps: m.node_ocr() }));
		// A step waiting for the answers to its tasks is at work as well.
		const asking = stepsAt(
			NODES,
			[nodeState('receive', 'ok'), nodeState('signal_llm', null, 'delegated')],
			[entry('receive', 1)],
			1,
			'processing'
		);
		const waiting = headlineOf(
			{ number: 1, current: true, status: 'processing' },
			asking,
			JOHNS,
			lookup,
			john
		);
		expect(waiting.title).toBe(m.run_running_at({ run: 1, steps: m.node_signal_llm() }));
	});

	it('tells why a run stops before filing, with the suggestion and its evidence', () => {
		const log = [entry('judge', 3, 'uncertain', spaceOpen)];
		const shown = stepsAt(
			NODES,
			[nodeState('judge', 'uncertain'), nodeState('file', null, 'waiting')],
			log,
			3,
			'review'
		);
		const headline = headlineOf(
			{ number: 3, current: true, status: 'review' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(headline.title).toBe(m.run_review({ run: 3 }));
		expect(headline.action).toBe('filing');
		expect(headline.detail).toBe(
			[
				m.run_why_space({ choice: m.move_hand_over({ name: 'Jane Doe' }) }),
				m.run_why_evidence({ name: 'Jane Doe' })
			].join(' ')
		);
		// The same run, looked at later: it stopped then, nothing waits for anyone now.
		const past = headlineOf(
			{ number: 3, current: false, status: 'review' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(past.title).toBe(m.run_review_past({ run: 3 }));
		expect(past.action).toBeNull();
	});

	/** Why run 3 stopped with this verdict, as John reads it. */
	const why = (verdict: Record<string, unknown>) =>
		headlineOf(
			{ number: 3, current: true, status: 'review' },
			stepsAt(
				NODES,
				[nodeState('judge', 'uncertain')],
				[entry('judge', 3, 'uncertain', verdict)],
				3,
				'review'
			),
			JOHNS,
			lookup,
			john
		).detail;
	const suggested = m.run_why_space({ choice: m.move_hand_over({ name: 'Jane Doe' }) });

	it('gives as evidence for a space only a person the text names for sure', () => {
		const persons = [{ user_id: ERIKA, strength: 'medium' }];
		expect(why({ ...spaceOpen, persons })).toBe(suggested);
	});

	it('names who would not see the document in the space suggested', () => {
		const [contact, space] = spaceOpen.fields;
		const unseen = (unseen_by: string[]) =>
			why({ fields: [contact, { ...space, unseen_by }], persons: [] });
		expect(unseen([JOHN])).toBe(`${suggested} ${m.run_why_unseen_one({ name: 'john' })}`);
		expect(unseen([JOHN, ERIKA])).toBe(
			`${suggested} ${m.run_why_unseen({ names: formatList(['john', 'Jane Doe']) })}`
		);
	});

	it('names the space of the person who looks as theirs, not as handed over', () => {
		const shown = stepsAt(
			NODES,
			[nodeState('judge', 'uncertain'), nodeState('file', null, 'waiting')],
			[entry('judge', 3, 'uncertain', spaceOpen)],
			3,
			'review'
		);
		const headline = headlineOf(
			{ number: 3, current: true, status: 'review' },
			shown,
			JOHNS,
			lookup,
			{ id: ERIKA, admin: true }
		);
		expect(headline.detail).toBe(
			m.run_why_space({ choice: m.filing_move({ space: m.space_personal() }) })
		);
	});

	it('names uncertain fields and asks for the review', () => {
		const output = { fields: [{ field: 'document_date', outcome: 'uncertain', confidence: 0 }] };
		const shown = stepsAt(
			NODES,
			[nodeState('judge', 'uncertain')],
			[entry('judge', 1, 'uncertain', output)],
			1,
			'review'
		);
		const headline = headlineOf(
			{ number: 1, current: true, status: 'review' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(headline.detail).toBe(m.run_why_fields({ fields: m.field_date() }));
		expect(headline.action).toBe('review');
	});

	it('tells a review a rule forces in a sentence of its own', () => {
		const output = {
			fields: [{ field: 'review', outcome: 'uncertain', confidence: 0, reason: "rule 'x': check" }]
		};
		const shown = stepsAt(
			NODES,
			[nodeState('apply_rules', 'uncertain'), nodeState('file', null, 'waiting')],
			[entry('apply_rules', 2, 'uncertain', output)],
			2,
			'review'
		);
		const headline = headlineOf(
			{ number: 2, current: true, status: 'review' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(headline.detail).toBe(m.run_why_rule_review());
	});

	it('tells where a run failed and why', () => {
		const log = [entry('ocr', 1, 'failed', {}, { reason: 'Ghostscript gave up' })];
		const shown = stepsAt(NODES, [nodeState('ocr', 'failed')], log, 1, 'failed');
		const headline = headlineOf(
			{ number: 1, current: true, status: 'failed' },
			shown,
			JOHNS,
			lookup,
			john
		);
		expect(headline).toEqual({
			tone: 'red',
			title: m.run_failed({ run: 1, steps: m.node_ocr() }),
			detail: 'Ghostscript gave up',
			action: 'reprocess'
		});
		// Looked at later, there is nothing to do about it any more.
		const past = { number: 1, current: false, status: 'failed' } as const;
		expect(headlineOf(past, shown, JOHNS, lookup, john).action).toBeNull();
	});

	it('tells whether a run went through by itself or after a person', () => {
		const clean = stepsAt(
			NODES,
			NODES.map((node) => nodeState(node)),
			NODES.map((node) => entry(node, 1)),
			1,
			'completed'
		);
		const run = { number: 1, current: true, status: 'completed' as const };
		expect(headlineOf(run, clean, JOHNS, lookup, john).title).toBe(m.run_through({ run: 1 }));
		const after = stepsAt(
			NODES,
			NODES.map((node) => nodeState(node)),
			[entry('judge', 1, 'uncertain'), confirmedEntry('judge', 2, 'uncertain', JOHN)],
			2,
			'completed'
		);
		expect(headlineOf({ ...run, number: 2 }, after, JOHNS, lookup, john).title).toBe(
			m.run_through_confirmed({ run: 2, name: 'john' })
		);
	});

	it('does not count for a run what a person or the system before gave an earlier one', () => {
		const imported = entry('judge', 1, 'ok', {}, { model_version: 'imported' });
		const title = (number: number, log: LogEntry[]) => {
			const states = NODES.map((node) => nodeState(node));
			const shown = stepsAt(NODES, states, log, number, 'completed');
			const run = { number, current: true, status: 'completed' } as const;
			return headlineOf(run, shown, JOHNS, lookup, john).title;
		};
		expect(title(1, [imported, entry('fields', 1)])).toBe(m.run_done({ run: 1 }));
		expect(title(2, [imported, entry('fields', 2)])).toBe(m.run_through({ run: 2 }));
	});
});

describe('changesOf', () => {
	const decided = (contact: string | null) => ({
		fields: [
			{ field: 'contact', outcome: 'ok', value: contact },
			{ field: 'space', outcome: 'uncertain', suggestion: ERIKAS }
		]
	});

	it('tells the decided values that changed since the run before', () => {
		const log = [
			entry('ocr', 2, 'uncertain', { pdfa: false }),
			entry('judge', 2, 'uncertain', decided(MUSTERVEREIN)),
			entry('ocr', 3, 'ok', { pdfa: true }),
			entry('judge', 3, 'uncertain', decided(BAKERY))
		];
		expect(changesOf(log, graph, 3, [3, 2, 1], lookup)).toEqual({
			since: 2,
			items: [
				m.run_change({
					field: m.field_contact(),
					before: 'Jugendverein Muster e.V.',
					after: 'Muster Bäckerei'
				}),
				m.run_change_pdfa()
			]
		});
	});

	it('tells a value that is gone, how many fields changed, and an archive no more PDF/A', () => {
		const fields = (first: string, second: string) => ({
			fields: [
				{ field: 'field:a', outcome: 'ok', value: first },
				{ field: 'field:b', outcome: 'ok', value: second }
			]
		});
		const log = [
			entry('ocr', 1, 'ok', { pdfa: true }),
			entry('judge', 1, 'ok', decided(BAKERY)),
			entry('fields', 1, 'ok', fields('12', '13')),
			entry('ocr', 2, 'ok', { pdfa: false }),
			entry('judge', 2, 'ok', decided(null)),
			entry('fields', 2, 'ok', fields('12', '14')),
			entry('fields', 3, 'ok', fields('15', '16')),
			entry('fields', 4, 'ok', fields('15', '16'))
		];
		const items = (run: number) => changesOf(log, graph, run, [4, 3, 2, 1], lookup)?.items;
		expect(items(2)).toEqual([
			m.run_change_unset({ field: m.field_contact() }),
			m.run_change_fields_one(),
			m.run_change_not_pdfa()
		]);
		expect(items(3)).toEqual([m.run_change_fields({ count: '2' })]);
		expect(items(4)).toBeUndefined();
	});

	it('tells nothing for the first run, nor when nothing changed', () => {
		const log = [
			entry('judge', 1, 'ok', decided(MUSTERVEREIN)),
			entry('judge', 2, 'ok', decided(MUSTERVEREIN))
		];
		expect(changesOf(log, graph, 1, [2, 1], lookup)).toBeNull();
		expect(changesOf(log, graph, 2, [2, 1], lookup)).toBeNull();
	});
});

describe('a space the document had none of', () => {
	it('is no change told, whichever run had none', () => {
		const [without, within] = [null, JOHNS].map((space) => ({
			fields: [{ field: 'space', outcome: 'ok', value: space }]
		}));
		for (const [before, after] of [
			[without, within],
			[within, without]
		]) {
			const log = [entry('judge', 1, 'ok', before), entry('judge', 2, 'ok', after)];
			expect(changesOf(log, graph, 2, [2, 1], lookup)).toBeNull();
		}
	});
});
