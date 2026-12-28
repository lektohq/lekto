/**
 * The runs of a document in its processing log: which there are, what a node did in one of
 * them, and how a past run ended. A run that starts at a node runs it and every node after it
 * again; the nodes before keep what they did in an earlier run, and a run works with that.
 */
import type { components } from '#lib/api/schema.ts';
import { object } from '#lib/json.ts';
import {
	descendants,
	isAtWork,
	type GraphNode,
	type Node,
	type NodeState,
	type Processing
} from '#lib/pipeline.ts';
import { usageOf } from '#lib/usage.ts';

type Lane = components['schemas']['Lane'];
type LogEntry = components['schemas']['LogEntry'];
type ProcessingStatus = components['schemas']['ProcessingStatus'];

/** Who wrote an entry that no model did: the `model_version` of the processing log (the backend's
 * `core/domain/pipeline.py`). */
export const WRITTEN_BY = {
	/** A person confirmed a node's results. */
	person: 'person',
	/** It came with the metadata of the system before. */
	imported: 'imported',
	/** Lekto computed template fields, beside the node's run. */
	templates: 'fields:template'
} as const;

/** The kinds of entries written beside a node's run that say nothing about how it ended: what
 * Lekto computed for template fields after its run. */
const BESIDE: ReadonlySet<string> = new Set([WRITTEN_BY.templates]);

/** Whether a person confirmed a node's results with `entry`; what else a person wrote (the space
 * they chose) does not count. */
export function isConfirmation(entry: Pick<LogEntry, 'model_version'>): boolean {
	return entry.model_version === WRITTEN_BY.person;
}

/** Whether a person wrote the entry (`person`, `person:space`) or it came with the metadata of
 * the system before, not the step itself. */
export function byPerson(entry: Pick<LogEntry, 'model_version'>): boolean {
	const version = entry.model_version ?? '';
	return (
		version === WRITTEN_BY.imported ||
		version === WRITTEN_BY.person ||
		version.startsWith(`${WRITTEN_BY.person}:`)
	);
}

/** Whether `entry` was written beside its node's run (`BESIDE`). */
export function beside(entry: LogEntry): boolean {
	return BESIDE.has(entry.model_version ?? '');
}

/** What sets off an entry once its run was done (`trigger` in its input): another type, whose
 * fields were read then, a change, a move, a rule applied to chosen documents, a date. */
const LATER: ReadonlySet<unknown> = new Set(['type', 'change', 'move', 'apply', 'date']);

/** Whether `entry` was written once its run was done (`LATER`). It tells how the step stands, but
 * no run began or lasted with it. */
function afterwards(entry: LogEntry): boolean {
	return LATER.has(object(entry.input).trigger);
}

/** Whether `entry` was written while its run went on. */
const during = (entry: LogEntry) => !beside(entry) && !afterwards(entry);

/** A node's last entry that tells how it ended: none written beside it (`beside`). */
export function lastOf(entries: readonly LogEntry[]): LogEntry | undefined {
	return entries.findLast((entry) => !beside(entry));
}

/** The runs in the log and the current one, the latest first. */
export function runNumbers(entries: readonly LogEntry[], current: number): number[] {
	return [...new Set([current, ...entries.map((entry) => entry.run)])].sort((a, b) => b - a);
}

/**
 * The nodes a past run started again: those that ran in it, and every node after one of them
 * (they were reset, whether or not they got to run). An entry written beside a node's run
 * (`beside`) does not run it, nor one written after it (`afterwards`).
 */
export function startedAgain(
	entries: readonly LogEntry[],
	graph: readonly GraphNode[],
	run: number
): Set<Node> {
	const again = new Set<Node>();
	const ran = entries.filter((entry) => entry.run === run && during(entry));
	for (const node of new Set(ran.map((entry) => entry.node))) {
		again.add(node);
		for (const after of descendants(graph, node)) again.add(after);
	}
	return again;
}

export interface NodeRun {
	/** The node's entries, in the order they were written. */
	entries: LogEntry[];
	/** The earlier run they are from, for a node the run did not start again; else null. */
	from: number | null;
}

/**
 * What `node` did in `run`: its entries of that run, or, if the run did not start it again
 * (`again` false), those of the latest earlier run that ran it, with the entries written beside
 * it or later (`afterwards`) in `run` after them.
 */
export function nodeRun(
	entries: readonly LogEntry[],
	node: Node,
	run: number,
	again: boolean
): NodeRun {
	const own = entries.filter((entry) => entry.node === node && entry.run === run);
	if (own.some(during) || again) return { entries: own, from: null };
	const before = entries.filter((entry) => entry.node === node && entry.run < run && during(entry));
	if (before.length === 0) return { entries: own, from: null };
	const from = Math.max(...before.map((entry) => entry.run));
	return { entries: [...before.filter((entry) => entry.run === from), ...own], from };
}

/** A node's state at the end of a past run, by its last entry (`lastOf`); null if it did not
 * run. */
export function stateOf(node: Node, entries: readonly LogEntry[]): NodeState | null {
	const last = lastOf(entries);
	if (!last) return null;
	const finished = new Date(new Date(last.started_at).getTime() + last.duration_ms);
	return {
		node,
		status: 'done',
		outcome: last.outcome,
		started_at: last.started_at,
		finished_at: finished.toISOString(),
		deadline: null
	};
}

/**
 * How a past run ended: done once it filed the document (also after a confirmation), else
 * failed or for review by the results it worked with, its own and those it kept.
 */
export function pastStatus(
	entries: readonly LogEntry[],
	graph: readonly GraphNode[],
	run: number
): ProcessingStatus {
	const again = startedAgain(entries, graph, run);
	const nodes = [...new Set(entries.map((entry) => entry.node))];
	const last = nodes.map((node) => lastOf(nodeRun(entries, node, run, again.has(node)).entries));
	if (last.some((entry) => entry?.node === 'file' && entry.run === run && entry.outcome === 'ok'))
		return 'completed';
	if (last.some((entry) => entry?.outcome === 'failed')) return 'failed';
	if (last.some((entry) => entry?.outcome === 'uncertain')) return 'review';
	return 'completed';
}

export interface RunSpan {
	started: string;
	/** When its last entry ended. */
	finished: string;
}

/** When a run began and when its last entry ended, by its entries; null without any. An entry
 * written later (`beside`: Lekto computed template fields days after; `afterwards`) does not
 * count. */
export function runSpan(entries: readonly LogEntry[], run: number): RunSpan | null {
	const own = entries.filter((entry) => entry.run === run && during(entry));
	if (own.length === 0) return null;
	const starts = own.map((entry) => new Date(entry.started_at).getTime());
	const ends = own.map((entry) => new Date(entry.started_at).getTime() + entry.duration_ms);
	return {
		started: new Date(Math.min(...starts)).toISOString(),
		finished: new Date(Math.max(...ends)).toISOString()
	};
}

/** The language model's tokens in a run; null if no entry reports any. */
export function runTokens(
	entries: readonly LogEntry[],
	run: number
): { input: number; output: number } | null {
	let input = 0;
	let output = 0;
	let any = false;
	for (const entry of entries) {
		if (entry.run !== run) continue;
		const usage = usageOf(entry.output);
		if (!usage) continue;
		any = true;
		input += usage.input ?? 0;
		output += usage.output ?? 0;
	}
	return any ? { input, output } : null;
}

export interface Glance {
	status: ProcessingStatus;
	/** When it began; null while nothing tells. */
	started: string | null;
	/** When it ended; null while it runs. */
	finished: string | null;
}

// How the first run ended by its lane, as the document keeps it (`first_lane`).
const FIRST_RUN_STATUS: Record<Lane, ProcessingStatus> = {
	green: 'completed',
	yellow: 'review',
	red: 'failed'
};

/**
 * A run at a glance: how it stands or ended, when it began and ended, by its entries; without
 * the log (`entries` null) the current run by the states of its nodes. A past first run ends
 * as the document keeps it (`firstLane`, which no later confirmation changes), else by the log.
 */
export function glance(
	entries: readonly LogEntry[] | null,
	graph: readonly GraphNode[],
	processing: Processing,
	run: number,
	firstLane: Lane | null = null
): Glance {
	const current = run === processing.run;
	const status = current
		? processing.status
		: run === 1 && firstLane !== null
			? FIRST_RUN_STATUS[firstLane]
			: pastStatus(entries ?? [], graph, run);
	let started: string | null;
	let finished: string | null;
	if (entries === null) {
		const times = (pick: (state: NodeState) => string | null) =>
			processing.nodes
				.map(pick)
				.filter((value): value is string => value !== null)
				.sort();
		started = times((state) => state.started_at)[0] ?? null;
		finished = times((state) => state.finished_at).at(-1) ?? null;
	} else {
		const span = runSpan(entries, run);
		const running = current
			? processing.nodes.filter(isAtWork).map((state) => state.started_at)
			: [];
		started =
			[span?.started, ...running]
				.filter((value): value is string => typeof value === 'string')
				.sort()[0] ?? null;
		finished = span?.finished ?? null;
	}
	return { status, started, finished: status === 'processing' ? null : finished };
}

/** How long a run took, in seconds; null while it runs or nothing tells. */
export function glanceSeconds(value: Glance): number | null {
	return value.started && value.finished
		? (new Date(value.finished).getTime() - new Date(value.started).getTime()) / 1000
		: null;
}
