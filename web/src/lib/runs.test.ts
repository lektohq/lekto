import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import type { Processing } from '#lib/pipeline.ts';
import {
	glance,
	glanceSeconds,
	lastOf,
	nodeRun,
	pastStatus,
	runNumbers,
	runSpan,
	runTokens,
	startedAgain,
	stateOf
} from './runs.ts';
import { processingOf } from '#lib/testing/documents.ts';
import { graphOf, logEntry, nodeState } from '#lib/testing/pipeline.ts';

type LogEntry = components['schemas']['LogEntry'];

const GRAPH = graphOf({
	receive: [],
	ocr: ['receive'],
	parse: ['ocr'],
	judge: ['parse'],
	fields: ['judge'],
	apply_rules: ['fields'],
	file: ['apply_rules']
});

function entry(
	node: LogEntry['node'],
	run: number,
	outcome: LogEntry['outcome'] = 'ok',
	started_at = '2026-10-14T08:49:01Z',
	extra: Partial<LogEntry> = {}
): LogEntry {
	return logEntry(node, run, { outcome, started_at, ...extra });
}

// Run 1 ends for review at the verdict; run 2 starts again at the verdict and ends for review
// at the fields; the owner confirms in run 2, and it files.
const LOG: LogEntry[] = [
	entry('receive', 1),
	entry('ocr', 1, 'uncertain'),
	entry('parse', 1, 'ok', '2026-10-14T08:49:05Z'),
	entry('judge', 1, 'uncertain', '2026-10-14T08:50:12Z'),
	entry('judge', 2, 'ok', '2026-10-14T08:51:54Z'),
	entry('fields', 2, 'uncertain', '2026-10-14T08:51:55Z'),
	entry('judge', 2, 'ok', '2026-10-14T09:30:00Z', { model_version: 'person' }),
	entry('apply_rules', 2, 'ok', '2026-10-14T09:30:01Z'),
	entry('file', 2, 'ok', '2026-10-14T09:30:02Z')
];

describe('runNumbers', () => {
	it('lists the runs of the log and the current one, the latest first', () => {
		expect(runNumbers(LOG, 2)).toEqual([2, 1]);
		expect(runNumbers(LOG, 3)).toEqual([3, 2, 1]);
		expect(runNumbers([], 1)).toEqual([1]);
	});
});

// Days after run 3 the document got another type, whose fields were read then.
const FILLED = entry('fields', 3, 'uncertain', '2026-10-18T08:00:00Z', {
	model_version: 'fake-llm 1',
	input: { trigger: 'type' }
});

describe('startedAgain', () => {
	it('starts nothing again for the fields of another type read later', () => {
		expect(startedAgain([...LOG, FILLED], GRAPH, 3).size).toBe(0);
	});

	it('takes the nodes that ran and every node after them', () => {
		expect([...startedAgain(LOG, GRAPH, 2)].sort()).toEqual(
			['apply_rules', 'fields', 'file', 'judge'].sort()
		);
		// Run 1 started everything; filing waited for the review.
		expect(startedAgain(LOG, GRAPH, 1).has('file')).toBe(true);
	});

	it('starts nothing again for template fields computed beside the steps', () => {
		const computed = entry('fields', 3, 'ok', '2026-10-15T08:00:00Z', {
			model_version: 'fields:template'
		});
		expect(startedAgain([...LOG, computed], GRAPH, 3).size).toBe(0);
	});
});

describe('nodeRun', () => {
	it('gives the entries of the run, in the order they were written', () => {
		const judged = nodeRun(LOG, 'judge', 2, true);
		expect(judged.from).toBeNull();
		expect(judged.entries.map((item) => item.model_version)).toEqual([null, 'person']);
	});

	it('keeps what a node not started again did in the latest earlier run', () => {
		const ocr = nodeRun(LOG, 'ocr', 2, false);
		expect(ocr.from).toBe(1);
		expect(ocr.entries).toEqual([LOG[1]]);
		expect(nodeRun(LOG, 'ocr', 3, false).from).toBe(1);
	});

	it('keeps the earlier run of a node beside which Lekto computed template fields', () => {
		const computed = entry('fields', 3, 'ok', '2026-10-15T08:00:00Z', {
			model_version: 'fields:template'
		});
		const log = [...LOG, computed];
		// Run 3 did not run the fields: what they read in run 2 stays, the computation after it.
		const fields = nodeRun(log, 'fields', 3, false);
		expect(fields.from).toBe(2);
		expect(fields.entries).toEqual([LOG[5], computed]);
		// It says nothing about how the step ended.
		expect(stateOf('fields', fields.entries)?.outcome).toBe('uncertain');
		expect(lastOf([computed])).toBeUndefined();
	});

	it('keeps the earlier run of a node that read the fields of another type later', () => {
		const fields = nodeRun([...LOG, FILLED], 'fields', 3, false);
		expect(fields).toEqual({ entries: [LOG[5], FILLED], from: 2 });
		// Unlike template fields it tells how the step stands.
		expect(lastOf(fields.entries)).toBe(FILLED);
	});

	it('gives nothing for a node started again that did not run', () => {
		expect(nodeRun(LOG, 'file', 1, true)).toEqual({ entries: [], from: null });
		expect(nodeRun(LOG, 'pages', 2, false)).toEqual({ entries: [], from: null });
	});
});

describe('stateOf', () => {
	it('ends with the last entry', () => {
		expect(stateOf('judge', nodeRun(LOG, 'judge', 2, true).entries)).toEqual({
			node: 'judge',
			status: 'done',
			outcome: 'ok',
			started_at: '2026-10-14T09:30:00Z',
			finished_at: '2026-10-14T09:30:01.000Z',
			deadline: null
		});
		expect(stateOf('file', [])).toBeNull();
	});
});

describe('pastStatus', () => {
	it('is done once the run filed, also after a confirmation', () => {
		expect(pastStatus(LOG, GRAPH, 2)).toBe('completed');
	});

	it('is for review or failed by the results the run worked with', () => {
		expect(pastStatus(LOG, GRAPH, 1)).toBe('review');
		const failed = [...LOG.slice(0, 3), entry('judge', 1, 'failed')];
		expect(pastStatus(failed, GRAPH, 1)).toBe('failed');
		// The uncertain OCR of run 1 still counts in a run that did not start it again.
		const kept = [...LOG.slice(0, 4), entry('judge', 2), entry('fields', 2)];
		expect(pastStatus(kept, GRAPH, 2)).toBe('review');
	});
});

describe('runSpan', () => {
	it('runs from the first entry to the end of the last', () => {
		expect(runSpan(LOG, 1)).toEqual({
			started: '2026-10-14T08:49:01.000Z',
			finished: '2026-10-14T08:50:13.000Z'
		});
		expect(runSpan(LOG, 3)).toBeNull();
	});

	it('leaves out the fields of another type read later, and the rules after them', () => {
		const log = [
			...LOG,
			{ ...FILLED, run: 1 },
			{ ...FILLED, node: 'apply_rules' as const, run: 1 }
		];
		expect(runSpan(log, 1)?.finished).toBe('2026-10-14T08:50:13.000Z');
	});

	it.each(['change', 'move', 'apply', 'date'])(
		'leaves out the rules set off by “%s” later',
		(trigger) => {
			const rules = { ...FILLED, node: 'apply_rules' as const, run: 1, input: { trigger } };
			expect(runSpan([...LOG, rules], 1)?.finished).toBe('2026-10-14T08:50:13.000Z');
		}
	);

	it('leaves out template fields computed beside the steps', () => {
		const computed = entry('fields', 1, 'ok', '2026-10-15T08:00:00Z', {
			model_version: 'fields:template'
		});
		expect(runSpan([...LOG, computed], 1)?.finished).toBe('2026-10-14T08:50:13.000Z');
		expect(runSpan([computed], 1)).toBeNull();
	});
});

describe('runTokens', () => {
	it('adds up the tokens of the run', () => {
		const tokens = { tokens: [{ prompt: 2000, completion: 200 }] };
		const log = [
			entry('judge', 1, 'ok', undefined, { output: tokens }),
			entry('fields', 2, 'ok', undefined, { output: tokens }),
			entry('fields', 2, 'ok', undefined, { output: tokens }),
			// An endpoint that told only what it wrote.
			entry('fields', 2, 'ok', undefined, { output: { tokens: [{ completion: 50 }] } })
		];
		expect(runTokens(log, 2)).toEqual({ input: 4000, output: 450 });
		expect(runTokens(LOG, 1)).toBeNull();
	});
});

describe('glance', () => {
	const processing = (status: Processing['status'], run: number): Processing =>
		processingOf({
			status,
			run,
			nodes: [
				nodeState('receive', 'ok', 'done', {
					started_at: '2026-10-14T08:49:01Z',
					finished_at: '2026-10-14T08:49:02Z'
				}),
				status === 'processing'
					? nodeState('ocr', null, 'running', { started_at: '2026-10-14T08:49:02Z' })
					: nodeState('ocr', 'ok', 'done', {
							started_at: '2026-10-14T08:49:02Z',
							finished_at: '2026-10-14T08:49:30Z'
						})
			]
		});

	it('reads a past run from the log and the current one from its state', () => {
		const past = glance(LOG, GRAPH, processing('review', 2), 1);
		expect(past).toEqual({
			status: 'review',
			started: '2026-10-14T08:49:01.000Z',
			finished: '2026-10-14T08:50:13.000Z'
		});
		expect(glanceSeconds(past)).toBe(72);
		expect(glance(LOG, GRAPH, processing('completed', 2), 2).status).toBe('completed');
	});

	it('begins a run whose first step still runs with that step', () => {
		const started = glance(LOG.slice(0, 4), GRAPH, processing('processing', 2), 2);
		expect(started).toMatchObject({ started: '2026-10-14T08:49:02Z', finished: null });
	});

	it('ends a past first run as the document keeps it, other runs by the log', () => {
		// The kept lane decides over what the log of run 1 tells (filed, or stopped for review).
		const settled = [...LOG.slice(0, 4), entry('file', 1, 'ok', '2026-10-14T08:50:14Z')];
		expect(glance(settled, GRAPH, processing('completed', 2), 1).status).toBe('completed');
		expect(glance(settled, GRAPH, processing('completed', 2), 1, 'yellow').status).toBe('review');
		expect(glance(LOG, GRAPH, processing('completed', 3), 1, 'red').status).toBe('failed');
		expect(glance(LOG, GRAPH, processing('completed', 3), 1, 'green').status).toBe('completed');
		// Only the first run, and only while it is past.
		expect(glance(LOG, GRAPH, processing('completed', 3), 2, 'red').status).toBe('completed');
		expect(glance(LOG, GRAPH, processing('review', 1), 1, 'green').status).toBe('review');
	});

	it('takes the states of the nodes without the log, and has no end while running', () => {
		expect(glance(null, GRAPH, processing('completed', 1), 1)).toEqual({
			status: 'completed',
			started: '2026-10-14T08:49:01Z',
			finished: '2026-10-14T08:49:30Z'
		});
		const running = glance(null, GRAPH, processing('processing', 1), 1);
		expect(running.finished).toBeNull();
		expect(glanceSeconds(running)).toBeNull();
	});
});
