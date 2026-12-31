// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import type { JobKind } from '#lib/jobs.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	ahead,
	aheadText,
	applicationResult,
	applyRequest,
	chainLines,
	follow,
	groupPreview,
	ownEffects,
	pollDelay,
	preselected,
	type Application,
	type PreviewItem
} from './apply.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

const item = (id: string, conflict = false): PreviewItem => ({
	document_id: id,
	title: id,
	contact_id: null,
	document_type_id: null,
	document_date: null,
	created_at: '2026-10-08T10:00:00Z',
	page_count: 1,
	changes: [{ field: 'tags', old: null, new: 't' }],
	conflicts: conflict
		? [{ field: 'contact', kind: 'conflict', reason: 'has another contact', reasons: [] }]
		: [],
	notes: [],
	outcome: { space_id: 's0', chain: [] },
	accepted: null,
	sends: [],
	sends_refused: [],
	reached: null
});

const application = (status: Application['status'], done: number): Application => ({
	id: 'a1',
	rule_id: 'r1',
	version: 2,
	status,
	total: 3,
	done,
	applied: done,
	unchanged: 0,
	skipped: [],
	error: null,
	created_at: '2026-10-08T10:00:00Z',
	finished_at: null
});

describe('applying a rule', () => {
	const items = [item('a'), item('b', true), item('c'), item('d', true)];

	it('chooses documents without a conflict', () => {
		expect(preselected(items)).toEqual(['a', 'c']);
	});

	it('applies conflicts only with their own consent', () => {
		const request = applyRequest(2, items, new Set(['a', 'b', 'c']), new Set(['d']));
		expect(request).toEqual({ version: 2, document_ids: ['a', 'c', 'd'], accept_conflicts: ['d'] });
		expect(applyRequest(2, items, new Set(), new Set()).document_ids).toEqual([]);
	});

	it('asks every second, later every three', () => {
		expect([0, 9000, 10_000, 60_000].map(pollDelay)).toEqual([1000, 1000, 3000, 3000]);
	});

	it('follows the progress until it is done', async () => {
		const answers = [application('running', 1), application('running', 2), application('done', 3)];
		const waits: number[] = [];
		const seen: number[] = [];
		const last = await follow(
			application('queued', 0),
			async () => answers.shift()!,
			(current) => seen.push(current.done),
			new AbortController().signal,
			async (ms) => void waits.push(ms)
		);
		expect([last.status, seen, waits]).toEqual(['done', [1, 2, 3], [1000, 1000, 1000]]);
	});

	it('asks on after a failure that passes, and stops at a refusal', async () => {
		const answers: (() => Application)[] = [
			() => application('running', 1),
			() => {
				throw new TypeError('Failed to fetch');
			},
			() => {
				throw new ApiError(502, null, null);
			},
			() => application('done', 3)
		];
		const seen: number[] = [];
		const waits: number[] = [];
		const last = await follow(
			application('queued', 0),
			async () => answers.shift()!(),
			(current) => seen.push(current.done),
			new AbortController().signal,
			async (ms) => void waits.push(ms)
		);
		expect([last.status, seen, waits.length]).toEqual(['done', [1, 3], 4]);

		// Gone, or no longer the caller's: asked once, not for ever.
		let asked = 0;
		await expect(
			follow(
				application('running', 1),
				async () => {
					asked += 1;
					throw new ApiError(404, null, null);
				},
				() => undefined,
				new AbortController().signal,
				async () => undefined
			)
		).rejects.toMatchObject({ status: 404 });
		expect(asked).toBe(1);
	});

	it('stops following when the page goes', async () => {
		const stop = new AbortController();
		const last = await follow(
			application('running', 1),
			async () => application('running', 2),
			() => stop.abort(),
			stop.signal,
			async () => undefined
		);
		expect(last.done).toBe(2);
		// Also while it waits to ask again: then it asks no more, and the page it left stays.
		const [asked, told] = [vi.fn(async () => application('running', 2)), vi.fn()];
		const gone = new AbortController();
		const wait = async () => gone.abort();
		await follow(application('running', 1), asked, told, gone.signal, wait);
		expect([asked, told].map((mock) => mock.mock.calls.length)).toEqual([0, 0]);
	});

	it('counts what a queued application waits for: the pipeline and the other applications', () => {
		const kind = (name: JobKind, running: number, due: number) => ({
			kind: name,
			running,
			due,
			planned: 5,
			failed: 1,
			done: 9
		});
		const kinds = [
			kind('pipeline.node', 1, 2),
			kind('pipeline.relate', 0, 3),
			kind('rules.apply', 1, 2),
			// The index and the classifier come after rule applications.
			kind('search.index', 1, 40),
			kind('classifier.check', 0, 1)
		];
		expect(ahead({ kinds })).toBe(8);
		expect(ahead({ kinds: [kind('rules.apply', 0, 1), kind('search.index', 1, 9)] })).toBe(0);
		expect([0, 1, 4].map(aheadText)).toEqual([
			m.rule_apply_next(),
			m.rule_apply_ahead_one(),
			m.rule_apply_ahead({ count: '4' })
		]);
	});

	it('says what a finished application did', () => {
		const done = {
			...application('done', 3),
			applied: 2,
			unchanged: 0,
			skipped: [{ document_id: 'c', reason: { code: 'skip_not_available' as const, params: {} } }]
		};
		expect(applicationResult(done)).toBe(
			m.rule_apply_result({ applied: '2', unchanged: '0', skipped: '1' })
		);
	});
});

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [{ id: 't1', name: 'Haushaltskosten' }],
	spaces: [
		{ id: 'mine', name: 'Personal', personal_of: 'u1', role: 'edit', members: [] },
		{ id: 'house', name: 'Haushalt', personal_of: null, role: 'edit', members: [] }
	],
	users: [
		{ id: 'u1', username: 'john', role: 'user', personal_space_id: 'mine' },
		{ id: 'u2', username: 'erika', role: 'user', personal_space_id: 'erikas' }
	]
});

const report = (
	name: string,
	applied: { field: string; old: unknown; new: unknown }[],
	notes: { field: string; kind: 'refused' | 'conflict' | 'skipped'; reason: string }[] = []
) => ({
	rule_id: name,
	version: 1,
	name,
	scope: 'space' as const,
	applied,
	// Without codes: the chain shows the API's text as it is (`reasons.test.ts` translates).
	notes: notes.map((note) => ({ ...note, reasons: [] })),
	sends: []
});

describe('the chain of a rule applied to a document', () => {
	it('names each space it enters and what its rules do there', () => {
		const lines = chainLines(
			{
				space_id: 'house',
				chain: [
					{
						space_id: 'house',
						rules: [report('Rechnungen', [{ field: 'tags', old: null, new: 't1' }])],
						moved_to: null,
						looped_to: null,
						problem: null
					}
				]
			},
			'Versorger',
			lookup,
			'u1'
		);
		expect(lines).toEqual([
			m.rule_chain_into({ space: 'Haushalt', rule: 'Versorger' }),
			m.rule_chain_then({
				change: `${m.field_tags()} Haushaltskosten`,
				rule: 'Rechnungen',
				space: 'Haushalt'
			}),
			m.rule_chain_end({ space: 'Haushalt' })
		]);
	});

	it('shows a hand-over, a loop and a space the reader cannot see', () => {
		const lines = chainLines(
			{
				space_id: 'erikas',
				chain: [
					{
						space_id: 'house',
						rules: [report('An Erika', [{ field: 'space', old: 'house', new: 'erikas' }])],
						moved_to: 'erikas',
						looped_to: null,
						problem: null
					},
					{
						space_id: 'erikas',
						rules: [
							report(
								'Weiter',
								[],
								[{ field: 'space', kind: 'refused', reason: 'no write access' }]
							),
							report('Zurück', [{ field: 'space', old: 'erikas', new: 'house' }])
						],
						moved_to: null,
						looped_to: 'house',
						problem: { code: 'text', params: { text: 'rules move it back and forth' } }
					}
				]
			},
			'Versorger',
			lookup,
			'u1'
		);
		expect(lines).toEqual([
			m.rule_chain_into({ space: 'Haushalt', rule: 'Versorger' }),
			m.rule_chain_moved({ space: 'erika', rule: 'An Erika', from: 'Haushalt' }),
			m.rule_chain_note({
				field: m.field_space(),
				reason: 'no write access',
				rule: 'Weiter',
				space: 'erika'
			}),
			m.rule_chain_loop({ spaces: 'Haushalt → erika → Haushalt' }),
			m.rule_chain_end({ space: 'erika' })
		]);
		const hidden = chainLines({ space_id: 'elsewhere', chain: [] }, 'Versorger', lookup, 'u1');
		expect(hidden).toEqual([m.rule_chain_into({ space: m.space_unseen(), rule: 'Versorger' })]);
	});

	it('says what was in the way of a rule and why the chain stops, not what did not apply', () => {
		const lines = chainLines(
			{
				space_id: 'house',
				chain: [
					{
						space_id: 'house',
						rules: [
							report(
								'Rechnungen',
								[],
								[
									{ field: 'contact', kind: 'conflict', reason: 'has another contact' },
									{ field: 'tags', kind: 'skipped', reason: 'the tag is gone' }
								]
							)
						],
						moved_to: null,
						looped_to: null,
						problem: { code: 'text', params: { text: 'the field takes no such value' } }
					}
				]
			},
			'Versorger',
			lookup,
			'u1'
		);
		expect(lines).toEqual([
			m.rule_chain_into({ space: 'Haushalt', rule: 'Versorger' }),
			m.rule_chain_note({
				field: m.field_contact(),
				reason: 'has another contact',
				rule: 'Rechnungen',
				space: 'Haushalt'
			}),
			m.rule_chain_problem({ problem: 'the field takes no such value' }),
			m.rule_chain_end({ space: 'Haushalt' })
		]);
	});
});

describe('the groups of a dry run', () => {
	it('says a conflict in the head only where it reads the same on every document', () => {
		const [a, b] = [item('a', true), item('b', true)];
		const other = { ...b, conflicts: [{ ...b.conflicts[0], reason: 'a person chose it' }] };
		const heads = (items: PreviewItem[]) => groupPreview(items).map((group) => group.conflicts);
		expect(heads([a, b])).toEqual([a.conflicts]);
		expect(heads([a, other])).toEqual([[]]);
	});

	const changing = (id: string, changes: PreviewItem['changes'], conflict = false) => ({
		...item(id, conflict),
		changes
	});
	const topic = { field: 'topic', old: null, new: 'savings' };

	it('puts documents the rule changes in the same fields together and says once what is alike', () => {
		const groups = groupPreview([
			changing('d', [topic], true),
			changing('a', [topic, { field: 'title', old: 'x', new: 'A 2026' }]),
			changing('b', [topic]),
			changing('c', [
				{ ...topic, old: 'giro' },
				{ field: 'title', old: 'y', new: 'C 2026' }
			])
		]);
		expect(groups.map((group) => group.items.map((entry) => entry.document_id))).toEqual([
			['a', 'c'],
			['b'],
			['d']
		]);
		// The same new topic, from different ones: the head leaves the old one out.
		expect(groups[0].shared).toEqual([{ field: 'topic', new: 'savings' }]);
		expect(ownEffects(groups[0].items[1], groups[0])).toEqual([
			{ field: 'title', old: 'y', new: 'C 2026' }
		]);
		expect(groups[1].shared).toEqual([topic]);
		// Those with a conflict come last, the conflict said once where it reads the same.
		expect(groups[2].conflict).toBe(true);
		expect(groups[2].conflicts.map((note) => note.field)).toEqual(['contact']);
	});

	it('says every tag a rule adds or removes, in the head or at the document', () => {
		const added = (tag: string) => ({ field: 'tags', old: null, new: tag });
		const removed = (tag: string) => ({ field: 'tags', old: tag, new: null });
		const said = (items: PreviewItem[]) => {
			const [group, ...others] = groupPreview(items);
			expect(others).toEqual([]);
			return [group.shared, ...group.items.map((entry) => ownEffects(entry, group))];
		};
		expect(
			said([changing('a', [added('x'), added('y')]), changing('b', [added('x'), added('y')])])
		).toEqual([[added('x'), added('y')], [], []]);
		expect(
			said([changing('a', [added('x'), added('y')]), changing('b', [added('z'), added('x')])])
		).toEqual([[added('x')], [added('y')], [added('z')]]);
		expect(said([changing('a', [removed('x')]), changing('b', [removed('y')])])).toEqual([
			[],
			[removed('x')],
			[removed('y')]
		]);
		expect(
			said([
				changing('a', [removed('x'), removed('y')]),
				changing('b', [removed('x'), removed('z')])
			])
		).toEqual([[removed('x')], [removed('y')], [removed('z')]]);
	});
});
