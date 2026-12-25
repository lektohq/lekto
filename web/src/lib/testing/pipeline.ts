/** Builders for tests of the processing: the graph of the pipeline, a node's state, an entry of
 * the log, as the API sends them. */
import type { components } from '#lib/api/schema.ts';
import type { GraphNode } from '#lib/pipeline.ts';
import { stepsOf, type Step } from '#lib/steps.ts';

type Node = components['schemas']['Node'];
type NodeState = components['schemas']['NodeStateOut'];
type LogEntry = components['schemas']['LogEntry'];
type ProcessingStatus = components['schemas']['ProcessingStatus'];
type Pipeline = components['schemas']['PipelineOut'];

/** The graph of a pipeline from what each node requires, in the order given. */
export function graphOf(requires: Partial<Record<Node, Node[]>>): GraphNode[] {
	return Object.entries(requires).map(([node, before]) => ({
		node: node as Node,
		requires: before ?? [],
		waits_for: []
	}));
}

/** What `GET /pipeline` answers: no nodes unless given, neither a vision model nor logos from the
 * web nor the search by meaning. */
export function pipelineOf(changes: Partial<Pipeline> = {}): Pipeline {
	return { nodes: [], vision: null, logo_fetch: false, meaning_search: false, ...changes };
}

/** The state of a node: done (`ok`) from 08:49:01 to 08:49:05, without times while it waits. */
export function nodeState(
	node: Node,
	outcome: NodeState['outcome'] = 'ok',
	status: NodeState['status'] = 'done',
	extra: Partial<Required<NodeState>> = {}
): Required<NodeState> {
	return {
		node,
		status,
		outcome,
		started_at: status === 'waiting' ? null : '2026-10-14T08:49:01Z',
		finished_at: status === 'done' ? '2026-10-14T08:49:05Z' : null,
		deadline: null,
		...extra
	};
}

/** An entry of the log: the node ran `ok` in `run` for a second, without input or output; another
 * outcome has a reason (`why`). */
export function logEntry(
	node: Node,
	run = 1,
	extra: Partial<Required<LogEntry>> = {}
): Required<LogEntry> {
	return {
		node,
		run,
		outcome: 'ok',
		reason: (extra.outcome ?? 'ok') === 'ok' ? null : 'why',
		reasons: [],
		confidence: null,
		model_version: null,
		by: null,
		via_token: null,
		input: {},
		output: {},
		pipeline_version: 'test',
		started_at: '2026-10-14T08:49:01Z',
		duration_ms: 1000,
		...extra
	};
}

/** The entry the inbox writes for a step a person overruled: `by` settled what had ended as
 * `before`, through the API token named `token`; `output` is what else it holds. */
export function confirmedEntry(
	node: Node,
	run: number,
	before: LogEntry['outcome'],
	by: string,
	output: Record<string, unknown> = {},
	token: string | null = null
): Required<LogEntry> {
	return logEntry(node, run, {
		model_version: 'person',
		by,
		via_token: token,
		output: { outcome_before: before, ...output }
	});
}

/** The steps of `nodes` in the current run `run`, with these states and entries of the log. */
export function stepsAt(
	nodes: Node[],
	states: NodeState[],
	log: LogEntry[] = [],
	run = 1,
	status: ProcessingStatus = 'processing'
): Step[] {
	return stepsOf(nodes, log, new Map(states.map((state) => [state.node, state])), {
		number: run,
		current: true,
		again: new Set(),
		status
	});
}
