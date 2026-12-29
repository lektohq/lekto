// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'svelte-sonner';
import {
	badGateway,
	fakeApi,
	held,
	notFound,
	offline,
	problem,
	sentTo,
	type Route
} from '#lib/testing/api.ts';
import { operationOf } from '#lib/testing/documents.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { session } from '#lib/session.svelte.ts';
import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
import { BulkRun, POLL, type BulkOperation } from './bulk.svelte.ts';
import { bulkResult } from './bulk.ts';

const operation = (
	status: BulkOperation['status'],
	done = 0,
	changes: Partial<BulkOperation> = {}
) => operationOf({ status, done, ...changes });

/** A page that hears of the actions it runs. */
const pageOf = () => ({
	onended: vi.fn(),
	onchanged: vi.fn(),
	names: () => ({ documents: [{ id: 'd1', title: 'Strom' }], lookup: null })
});

/** The buttons of a toast. */
type Buttons = {
	cancel?: { label: string; onClick: () => void };
	action?: { label: string; onClick: () => void };
};

const locale = getLocale();

afterEach(() => {
	skippedDialog.close();
	setLocale(locale, { reload: false });
});

describe('what an action on many documents did, in a line', () => {
	/** The line of a done action that changed two documents, and found `unchanged` more so. */
	const said = (unchanged: number, kind: BulkOperation['kind'] = 'confirm') =>
		bulkResult(operationOf({ status: 'done', kind, total: 2 + unchanged, unchanged }));

	it('names the documents that were so already, one of them in the singular', () => {
		setLocale('de', { reload: false });
		expect(said(0)).toBe('2 geändert.');
		expect(said(1)).toBe('2 geändert. 1 war schon so.');
		expect(said(1_200)).toBe('2 geändert. 1.200 waren schon so.');
	});

	it('names only what came back, or went for good', () => {
		setLocale('de', { reload: false });
		expect(said(1, 'restore')).toBe('2 wiederhergestellt.');
		expect(said(1, 'purge')).toBe('2 endgültig gelöscht.');
	});
});

describe('an action on many documents, as the page follows it', () => {
	it('polls every second until the action is done, then tells the page', async () => {
		vi.useFakeTimers();
		const answers = [operation('running', 1), operation('done', 2)];
		const polls: string[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': (_request, url) => {
					polls.push(url.pathname);
					return answers.shift() ?? operation('done', 2);
				}
			})
		);
		const page = pageOf();
		const run = new BulkRun(page);
		await run.start({ ids: ['d1', 'd2'], query: {} }, { kind: 'confirm' });
		expect(run.busy).toBe(true);
		expect(run.operation?.status).toBe('queued');
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.operation?.done).toBe(1);
		expect(page.onended).not.toHaveBeenCalled();
		expect(page.onchanged).not.toHaveBeenCalled();
		await vi.advanceTimersByTimeAsync(POLL);
		expect(polls).toHaveLength(2);
		expect(run.busy).toBe(false);
		expect(page.onended).toHaveBeenCalledExactlyOnceWith(['d1', 'd2']);
		expect(page.onchanged).toHaveBeenCalledOnce();
		run.stop();
	});

	it('asks on after a failure that passes, and ends at a refusal', async () => {
		vi.useFakeTimers();
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const answers: Route[] = [
			badGateway,
			() => operation('running', 1),
			// Gone: the API says so every time it is asked.
			() => notFound('bulk operation', 'op-1')
		];
		let polls = 0;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': (...asked) => {
					polls += 1;
					return (answers.shift() ?? answers[0])(...asked);
				}
			})
		);
		const page = pageOf();
		const run = new BulkRun(page);
		await run.start({ ids: ['d1', 'd2'], query: {} }, { kind: 'confirm' });
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.busy).toBe(true); // the 502 passes
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.operation?.done).toBe(1);
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.busy).toBe(false);
		expect(failed).toHaveBeenCalledOnce();
		expect(page.onended).toHaveBeenCalledOnce();
		expect(page.onchanged).toHaveBeenCalledOnce();
		await vi.advanceTimersByTimeAsync(POLL * 5);
		expect(polls).toBe(3); // not asked for ever
	});

	it('keeps the action that skipped documents until the next one starts', async () => {
		vi.useFakeTimers();
		vi.spyOn(toast, 'warning').mockImplementation(() => '');
		vi.spyOn(toast, 'success').mockImplementation(() => '');
		const skipped = operation('done', 2, {
			skipped: [{ document_id: 'd2', reason: reasonOf('text', { text: 'in processing' }) }]
		});
		const answers = [skipped, operation('done', 2)];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': () => answers.shift()
			})
		);
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1', 'd2'], query: {} }, { kind: 'confirm' });
		expect(run.last).toBeNull();
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.busy).toBe(false);
		expect(run.last?.skipped).toHaveLength(1);
		// Still there long after the toast went.
		await vi.advanceTimersByTimeAsync(60_000);
		expect(run.last?.skipped).toHaveLength(1);
		// The next action: its own outcome counts.
		await run.start({ ids: ['d1'], query: {} }, { kind: 'confirm' });
		expect(run.last).toBeNull();
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.last).toBeNull();
		run.stop();
	});

	it.each(['confirm', 'delete'] as const)(
		'warns where every document of a %s was skipped, with the way to the details',
		async (kind) => {
			vi.useFakeTimers();
			const warning = vi.spyOn(toast, 'warning').mockImplementation(() => '');
			const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
			const skipped = operation('done', 1, {
				kind,
				changed: 0,
				skipped: [{ document_id: 'd1', reason: reasonOf('text', { text: 'in processing' }) }]
			});
			vi.stubGlobal(
				'fetch',
				fakeApi({
					'POST /api/v1/documents/bulk': () => operation('queued'),
					'GET /api/v1/documents/bulk/op-1': () => skipped
				})
			);
			const page = pageOf();
			const run = new BulkRun(page);
			await run.start({ ids: ['d1'], query: {} }, { kind });
			await vi.advanceTimersByTimeAsync(POLL);
			expect(success).not.toHaveBeenCalled();
			expect(warning).toHaveBeenCalledOnce();
			(warning.mock.calls[0][1] as unknown as Buttons).action?.onClick();
			const shown = { skipped: skipped.skipped, titles: { d1: 'Strom' }, lookup: null };
			expect(skippedDialog.shown).toEqual(shown);
			run.stop();
		}
	);

	it('says where deleted documents lie, and takes those chosen by id back', async () => {
		vi.useFakeTimers();
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const sent: unknown[] = [];
		const done = (kind: BulkOperation['kind']) => operation('done', 2, { kind });
		const answers = [done('delete'), done('restore')];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return operation('queued');
				},
				'GET /api/v1/documents/bulk/op-1': () => answers.shift()
			})
		);
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1', 'd2'], query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		const [text, options] = success.mock.calls[0];
		expect(text).toBe(m.trash_toast_count({ count: '2' }));
		const { cancel, action } = options as unknown as Buttons;
		expect(cancel?.label).toBe(m.trash_title());
		expect(action?.label).toBe(m.trash_undo());
		action?.onClick();
		await vi.advanceTimersByTimeAsync(0);
		expect(sent.at(-1)).toEqual({ document_ids: ['d1', 'd2'], action: { kind: 'restore' } });
		await vi.advanceTimersByTimeAsync(POLL);
		expect(success).toHaveBeenLastCalledWith(m.trash_restored_count({ count: '2' }));
		run.stop();
	});

	it('says where the deleted documents lie also when others were skipped, and takes only those back', async () => {
		vi.useFakeTimers();
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const warning = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const sent: unknown[] = [];
		const deleted = operation('done', 3, {
			kind: 'delete',
			total: 3,
			skipped: [{ document_id: 'd3', reason: reasonOf('text', { text: 'in processing' }) }]
		});
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': async (request) => {
					sent.push(await request.json());
					return operation('queued');
				},
				'GET /api/v1/documents/bulk/op-1': () => deleted
			})
		);
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1', 'd2', 'd3'], query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		expect(warning).not.toHaveBeenCalled();
		const [text, options] = success.mock.calls[0];
		expect(text).toBe(m.trash_toast_count({ count: '2' }));
		const { cancel, action, description } = options as unknown as Buttons & {
			description?: string;
		};
		expect(description).toBe(m.bulk_skipped({ count: '1' }));
		expect(cancel?.label).toBe(m.trash_title());
		expect(action?.label).toBe(m.trash_undo());
		// The details of the skipped one stay with the bar.
		expect(run.last?.skipped).toHaveLength(1);
		// The skipped one did not go there: it is not restored.
		action?.onClick();
		await vi.advanceTimersByTimeAsync(0);
		expect(sent.at(-1)).toEqual({ document_ids: ['d1', 'd2'], action: { kind: 'restore' } });
		run.stop();
	});

	it.each([
		['one document', 1, () => m.trash_purged_count_one()],
		['two documents', 2, () => m.trash_purged_count({ count: '2' })]
	])('says that %s was deleted for good', async (_what, changed, words) => {
		vi.useFakeTimers();
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': () =>
					operation('done', changed, { kind: 'purge', changed, total: changed })
			})
		);
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1', 'd2'].slice(0, changed), query: {} }, { kind: 'purge' });
		await vi.advanceTimersByTimeAsync(POLL);
		expect(success).toHaveBeenCalledExactlyOnceWith(words());
	});

	it('takes the words of a search along only where the action is for every hit', async () => {
		const api = fakeApi({ 'POST /api/v1/documents/bulk': () => operation('queued') });
		vi.stubGlobal('fetch', api);
		const sent = () => sentTo(api, 'POST /api/v1/documents/bulk');
		const every = new BulkRun(pageOf());
		await every.start({ ids: null, query: {}, words: 'Muster' }, { kind: 'delete' });
		expect(await sent()).toEqual({ document_ids: null, q: 'Muster', action: { kind: 'delete' } });
		every.stop();
		const chosen = new BulkRun(pageOf());
		await chosen.start({ ids: ['d1'], query: {}, words: 'Muster' }, { kind: 'delete' });
		expect(await sent()).toEqual({ document_ids: ['d1'], action: { kind: 'delete' } });
		chosen.stop();
	});

	it('offers no way back for every hit of a search', async () => {
		vi.useFakeTimers();
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': () => operation('done', 2, { kind: 'delete' })
			})
		);
		const run = new BulkRun(pageOf());
		await run.start({ ids: null, query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		const [, options] = success.mock.calls[0];
		const { cancel, action } = options as unknown as Buttons;
		expect(cancel?.label).toBe(m.trash_title());
		expect(action).toBeUndefined();
		run.stop();
	});

	it('changes nothing after it is stopped, even by a poll that was in flight', async () => {
		vi.useFakeTimers();
		const poll = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () => operation('queued'),
				'GET /api/v1/documents/bulk/op-1': poll.route
			})
		);
		const page = pageOf();
		const run = new BulkRun(page);
		await run.start({ ids: ['d1'], query: {} }, { kind: 'confirm' });
		await vi.advanceTimersByTimeAsync(POLL);
		expect(poll.asked).toBe(1);
		// The page is left while the answer is on its way.
		run.stop();
		poll.answer(operation('done', 1));
		await vi.advanceTimersByTimeAsync(POLL * 3);
		expect(poll.asked).toBe(1);
		expect(run.operation?.status).toBe('queued');
		expect(page.onended).not.toHaveBeenCalled();
		expect(page.onchanged).not.toHaveBeenCalled();
	});

	it('runs one action at a time, busy from the call on', async () => {
		const started = held();
		const api = fakeApi({ 'POST /api/v1/documents/bulk': started.route });
		vi.stubGlobal('fetch', api);
		const run = new BulkRun(pageOf());
		const first = run.start({ ids: ['d1'], query: {} }, { kind: 'delete' });
		expect(run.busy).toBe(true);
		await run.start({ ids: ['d1'], query: {} }, { kind: 'delete' });
		expect(api).toHaveBeenCalledOnce();
		started.answer(operation('queued'));
		await first;
		expect(run.busy).toBe(true);
		run.stop();
	});

	it('is free again where the API refuses an action', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/documents/bulk': () =>
					problem(422, { code: 'bulk_too_many', params: { max: 500 } })
			})
		);
		const run = new BulkRun(pageOf());
		await expect(run.start({ ids: ['d1'], query: {} }, { kind: 'confirm' })).rejects.toThrow();
		expect(run.busy).toBe(false);
	});
});

describe('taking deleted documents back from the toast', () => {
	beforeEach(() => {
		vi.useFakeTimers();
	});

	/** Each action is an operation of its own, `op-1`, `op-2` and so on, done when first asked for
	 * unless `stands` says how the nth stands. What was started stands in `sent`. */
	function serve(stands: (nth: number) => Partial<BulkOperation> = () => ({})) {
		const sent: { kind: BulkOperation['kind']; ids: string[] }[] = [];
		const nthOf = (
			nth: number,
			status: BulkOperation['status'],
			changes: Partial<BulkOperation> = {}
		) => {
			const { kind, ids } = sent[nth - 1];
			const done = status === 'done' ? ids.length : 0;
			return operation(status, done, { id: `op-${nth}`, kind, total: ids.length, ...changes });
		};
		const polled = [1, 2, 3, 4].map((nth) => [
			`GET /api/v1/documents/bulk/op-${nth}`,
			() => nthOf(nth, 'done', stands(nth))
		]);
		const api = fakeApi({
			...Object.fromEntries(polled),
			'POST /api/v1/documents/bulk': async (request) => {
				const body = await request.json();
				sent.push({ kind: body.action.kind, ids: body.document_ids });
				return nthOf(sent.length, 'queued');
			}
		});
		vi.stubGlobal('fetch', api);
		return { api, sent };
	}

	const told = () => vi.spyOn(toast, 'success').mockImplementation(() => '');
	/** "Rückgängig" of the toast `call`. */
	const undo = (call: unknown[] | undefined) => (call?.[1] as Buttons).action?.onClick();

	it('takes back those of its own action, beside one that runs, and leaves the choice', async () => {
		const success = told();
		let running = true;
		const { sent } = serve((nth) =>
			nth === 2 && running ? { status: 'running', done: 0, changed: 0 } : {}
		);
		const page = pageOf();
		const run = new BulkRun(page);
		await run.start({ ids: ['d1'], query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		await run.start({ ids: ['d2'], query: {} }, { kind: 'delete' });
		page.onended.mockClear();
		page.onchanged.mockClear();
		undo(success.mock.calls[0]);
		await vi.advanceTimersByTimeAsync(POLL * 2);
		expect(success).toHaveBeenLastCalledWith(m.trash_restored_count_one());
		expect(run.operation?.id).toBe('op-2');
		expect(page.onchanged).toHaveBeenCalledOnce();
		expect(page.onended).not.toHaveBeenCalled();
		running = false;
		await vi.advanceTimersByTimeAsync(POLL);
		expect(run.busy).toBe(false);
		undo(success.mock.lastCall);
		await vi.advanceTimersByTimeAsync(0);
		expect(sent).toEqual([
			{ kind: 'delete', ids: ['d1'] },
			{ kind: 'delete', ids: ['d2'] },
			{ kind: 'restore', ids: ['d1'] },
			{ kind: 'restore', ids: ['d2'] }
		]);
		run.stop();
	});

	it.each([
		['what came back', {}, 'success', [m.trash_restored_count({ count: '2' })]],
		[
			'that some were skipped',
			{
				changed: 1,
				skipped: [{ document_id: 'd2', reason: reasonOf('skip_not_available') }]
			},
			'warning',
			[
				m.bulk_restored({ changed: '1' }),
				{
					description: m.bulk_skipped({ count: '1' }),
					action: { label: m.bulk_details(), onClick: expect.any(Function) }
				}
			]
		],
		[
			'that it failed',
			{ status: 'failed', changed: 0 },
			'error',
			[m.bulk_failed(), { description: m.bulk_restored({ changed: '0' }) }]
		]
	] as [string, Partial<BulkOperation>, 'success' | 'warning' | 'error', unknown[]][])(
		'says %s, also once the page is left',
		async (_what, end, kind, words) => {
			const success = told();
			serve((nth) => (nth === 2 ? end : {}));
			const page = pageOf();
			const run = new BulkRun(page);
			await run.start({ ids: ['d1', 'd2'], query: {} }, { kind: 'delete' });
			await vi.advanceTimersByTimeAsync(POLL);
			run.stop();
			page.onchanged.mockClear();
			const said = kind === 'success' ? success : vi.spyOn(toast, kind).mockReturnValue('');
			undo(success.mock.calls[0]);
			await vi.advanceTimersByTimeAsync(POLL);
			expect(said).toHaveBeenLastCalledWith(...words);
			expect(page.onchanged).not.toHaveBeenCalled();
			const { action } = (said.mock.lastCall?.[1] ?? {}) as Partial<Buttons>;
			action?.onClick();
			expect(skippedDialog.shown?.skipped ?? []).toEqual(kind === 'warning' ? end.skipped : []);
		}
	);

	it('says that nothing came back, also once the page is left', async () => {
		const success = told();
		serve();
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1'], query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		run.stop();
		const failed = vi.spyOn(toast, 'error').mockReturnValue('');
		vi.stubGlobal('fetch', fakeApi({ 'POST /api/v1/documents/bulk': offline }));
		undo(success.mock.calls[0]);
		await vi.advanceTimersByTimeAsync(0);
		expect(failed).toHaveBeenCalledWith(m.error_network());
	});

	it('asks no longer once its user signed out', async () => {
		const success = told();
		signIn();
		const { api } = serve();
		const run = new BulkRun(pageOf());
		await run.start({ ids: ['d1'], query: {} }, { kind: 'delete' });
		await vi.advanceTimersByTimeAsync(POLL);
		run.stop();
		undo(success.mock.calls[0]);
		await vi.advanceTimersByTimeAsync(0);
		session.clear();
		const asked = api.mock.calls.length;
		await vi.advanceTimersByTimeAsync(POLL * 3);
		expect(api).toHaveBeenCalledTimes(asked);
		expect(success).toHaveBeenCalledOnce();
	});
});
