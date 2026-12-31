import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import type { Node, NodeState } from '#lib/pipeline.ts';
import { countsOf, phaseSeconds, phasesOf, stepsOf, stuck } from './steps.ts';
import { logEntry, nodeState, stepsAt, confirmedEntry } from '#lib/testing/pipeline.ts';

type LogEntry = components['schemas']['LogEntry'];
type ProcessingStatus = components['schemas']['ProcessingStatus'];

const NODES: Node[] = ['receive', 'ocr', 'signal_llm', 'judge', 'relate', 'apply_rules', 'file'];

function past(log: LogEntry[], run: number, status: ProcessingStatus) {
	return stepsOf(NODES, log, new Map(), { number: run, current: false, again: new Set(), status });
}

const judgeOf = (steps: ReturnType<typeof stepsAt>) => steps.find((step) => step.node === 'judge');

/** A fixed moment: nothing here depends on the clock. */
const NOW = new Date('2026-10-13T10:00:00Z');

describe('stepsOf and phasesOf', () => {
	it('puts the steps of a run into the four phases, in graph order', () => {
		const steps = stepsAt(
			NODES,
			NODES.map((node) => nodeState(node))
		);
		expect(phasesOf(steps).map((group) => [group.phase, group.steps.map((s) => s.node)])).toEqual([
			['read', ['receive', 'ocr']],
			['recognise', ['signal_llm']],
			['decide', ['judge', 'relate']],
			['file', ['apply_rules', 'file']]
		]);
	});

	it('reads a past run from its entries and keeps what it did not start again', () => {
		const log = [
			logEntry('receive', 1),
			logEntry('ocr', 1),
			logEntry('judge', 1, { outcome: 'uncertain' }),
			logEntry('judge', 2)
		];
		const steps = stepsOf(NODES, log, new Map(), {
			number: 2,
			current: false,
			again: new Set<Node>(['judge', 'apply_rules', 'file']),
			status: 'review'
		});
		const judge = steps.find((step) => step.node === 'judge');
		expect(judge?.state?.outcome).toBe('ok');
		expect(steps.find((step) => step.node === 'ocr')?.done.from).toBe(1);
		// Started again but never got to run.
		expect(steps.find((step) => step.node === 'file')?.state).toBeNull();
	});
});

describe('phaseSeconds', () => {
	it('runs from the first start to the last end, without what an earlier run did', () => {
		const states = [
			{
				...nodeState('receive', 'ok'),
				started_at: '2026-10-14T08:00:00Z',
				finished_at: '2026-10-14T08:00:01Z'
			},
			{
				...nodeState('ocr', 'ok'),
				started_at: '2026-10-14T09:00:00Z',
				finished_at: '2026-10-14T09:00:04.5Z'
			}
		];
		// Run 2 started at the OCR: the receiving is run 1's.
		const steps = stepsAt(NODES, [...states], [logEntry('receive', 1), logEntry('ocr', 2)], 2);
		const read = steps.filter((step) => ['receive', 'ocr'].includes(step.node));
		expect(phaseSeconds(read, NOW)).toBe(4.5);
		expect(
			phaseSeconds(
				steps.filter((step) => step.node === 'file'),
				NOW
			)
		).toBeNull();
	});

	it('counts a running step up to now', () => {
		const steps = stepsAt(NODES, [nodeState('signal_llm', null, 'running')]);
		const now = new Date('2026-10-14T08:49:11Z');
		expect(
			phaseSeconds(
				steps.filter((step) => step.node === 'signal_llm'),
				now
			)
		).toBe(10);
	});
});

describe('stuck', () => {
	it('names what failed, else what is uncertain', () => {
		const all = (overrides: Partial<Record<Node, NodeState>>) =>
			stepsAt(
				NODES,
				NODES.map((node) => overrides[node] ?? nodeState(node))
			);
		expect(
			stuck(all({ judge: nodeState('judge', 'uncertain'), ocr: nodeState('ocr', 'failed') })).map(
				(step) => step.node
			)
		).toEqual(['ocr']);
		expect(stuck(all({ judge: nodeState('judge', 'uncertain') })).map((step) => step.node)).toEqual(
			['judge']
		);
		expect(stuck(all({}))).toEqual([]);
	});
});

describe('countsOf', () => {
	it('counts how the steps of a run stand, and what it kept from an earlier run', () => {
		const log = [
			logEntry('receive', 1),
			logEntry('ocr', 2),
			logEntry('judge', 2, { outcome: 'uncertain' })
		];
		const steps = stepsAt(
			NODES,
			[
				nodeState('receive', 'ok'),
				nodeState('ocr', 'ok'),
				nodeState('signal_llm', null, 'running'),
				nodeState('judge', 'uncertain'),
				nodeState('apply_rules', null, 'skipped'),
				nodeState('file', null, 'waiting')
			],
			log,
			2
		);
		expect(countsOf(steps)).toEqual({
			done: 1,
			uncertain: 1,
			failed: 0,
			running: 1,
			waiting: 1,
			skipped: 1,
			carried: 1,
			carriedFrom: 1
		});
	});

	it('counts a step that waits for its answers from outside as running', () => {
		const steps = stepsAt(NODES, [nodeState('apply_rules', null, 'delegated')]);
		expect(countsOf(steps)).toMatchObject({ running: 1, done: 0 });
	});

	it('names no run the kept steps are from where they are from several', () => {
		const states = NODES.map((node) => nodeState(node));
		const log = [logEntry('receive', 1), logEntry('ocr', 2), logEntry('judge', 3)];
		expect(countsOf(stepsAt(NODES, states, log, 3))).toMatchObject({
			carried: 2,
			carriedFrom: null
		});
	});
});

describe('overruled steps', () => {
	it('tells a step a person confirmed in the inbox', () => {
		const log = [
			logEntry('judge', 1, { outcome: 'uncertain' }),
			confirmedEntry('judge', 2, 'uncertain', 'user-1')
		];
		const steps = stepsAt(
			NODES,
			NODES.map((node) => nodeState(node)),
			log,
			2,
			'completed'
		);
		expect(judgeOf(steps)?.overruled).toBe('confirmed');
		expect(judgeOf(past(log, 2, 'completed'))?.overruled).toBe('confirmed');
	});

	it('tells a step the rules settled in its run, also once the run is past', () => {
		const log = [
			logEntry('judge', 1, { outcome: 'uncertain' }),
			logEntry('apply_rules', 1),
			logEntry('file', 1)
		];
		const live = stepsAt(
			NODES,
			NODES.map((node) => nodeState(node)),
			log,
			1,
			'completed'
		);
		expect(judgeOf(live)?.overruled).toBe('settled');
		const filed = judgeOf(past(log, 1, 'completed'));
		expect(filed?.state?.outcome).toBe('ok');
		expect(filed?.overruled).toBe('settled');
	});

	it('leaves a step as it ended where nothing overruled it', () => {
		const log = [logEntry('judge', 1, { outcome: 'uncertain' })];
		const stopped = judgeOf(past(log, 1, 'review'));
		expect(stopped?.state?.outcome).toBe('uncertain');
		expect(stopped?.overruled).toBeNull();
		const waiting = stepsAt(NODES, [nodeState('judge', 'uncertain')], log, 1, 'review');
		expect(judgeOf(waiting)?.overruled).toBeNull();
		expect(
			judgeOf(stepsAt(NODES, [nodeState('judge', 'ok')], [logEntry('judge', 1)]))?.overruled
		).toBeNull();
	});
});
