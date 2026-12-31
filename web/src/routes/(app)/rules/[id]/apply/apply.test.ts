// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import { toast } from 'svelte-sonner';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto } from '$app/navigation';
import { bulkDocuments } from '#lib/bulk.ts';
import { formatDate } from '#lib/i18n.ts';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
import { calls, fakeApi, held, inTurn, masterData, problem, sentTo } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { applicationResult } from '#lib/rules/apply.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import Page from './+page.svelte';
import { ruleOf } from '#lib/testing/rules.ts';
import { signIn } from '#lib/testing/session.ts';
import { jobsSummaryOf } from '#lib/testing/system.ts';
import { elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';

type Preview = components['schemas']['ApplyPreviewOut'];
type Application = components['schemas']['RuleApplicationOut'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const rule = ruleOf({
	name: 'Musterbank Depot',
	enabled: false,
	triggers: ['ingest', 'change']
});

const row = (id: string): Preview['items'][number] => ({
	document_id: id,
	title: `Auszug ${id}`,
	contact_id: null,
	document_type_id: null,
	document_date: '2026-09-30',
	created_at: '2026-10-01T12:00:00Z',
	page_count: 2,
	changes: [{ field: 'title', old: 'alt', new: 'neu' }],
	conflicts: [],
	notes: [],
	sends: [],
	sends_refused: [],
	outcome: { space_id: 's1', chain: [] },
	accepted: null,
	reached: null
});

const preview = (ids: string[], next: string | null, max = 1000): Preview => ({
	rule_id: 'r1',
	version: 1,
	items: ids.map(row),
	next_cursor: next,
	looked_at: 200,
	total: 800,
	max_documents: max
});

const application = (status: Application['status']): Application => ({
	id: 'a1',
	rule_id: 'r1',
	version: 1,
	status,
	total: 1,
	done: 0,
	applied: 0,
	unchanged: 0,
	skipped: [],
	error: null,
	created_at: '2026-11-02T12:00:00Z',
	finished_at: null
});

/** A fake API whose preview pages answer only when `release` is called, one each. */
function heldPages(pages: Preview[], routes: Parameters<typeof fakeApi>[0] = {}) {
	const previewed = held();
	let released = 0;
	const api = fakeApi({
		...masterData(),
		'GET /api/v1/rules/r1': () => rule,
		'POST /api/v1/rules/r1/apply/preview': previewed.route,
		...routes
	});
	vi.stubGlobal('fetch', api);
	const previews = () => calls(api).filter((call) => call.endsWith('/apply/preview')).length;
	const release = async () => {
		await waitFor(() => expect(previewed.asked).toBeGreaterThan(released));
		previewed.answer(pages[released], released++);
	};
	return { api, previews, release };
}

/** The box of the document `id` in the dry run. */
const chosen = (id: string) =>
	screen.findByRole('checkbox', { name: m.rule_select_document({ title: `Auszug ${id}` }) });

const looked = (checked: string, count: string) =>
	m.rule_preview_loading({ checked, total: '800', count });

beforeEach(() => {
	goTo('/ui/rules/r1/apply', { id: 'r1' });
	signIn('admin');
});

afterEach(() => {
	session.clear();
	vi.clearAllMocks();
});

describe("a rule's dry run", () => {
	it('names for a rule by date the day each date was reached', async () => {
		const page = preview(['a'], null);
		page.items[0].reached = '2026-12-01';
		const { release } = heldPages([page], {
			'GET /api/v1/rules/r1': () => ({ ...rule, triggers: ['date'] })
		});
		render(Page);
		await release();
		expect(
			await screen.findByText(m.rule_apply_reached({ day: formatDate('2026-12-01') }))
		).toBeTruthy();
		expect(screen.getByText(m.rule_apply_dates_hint(), { exact: false })).toBeTruthy();
	});

	it('shows how far it has come while pages without a hit go by', async () => {
		const { release } = heldPages([
			preview([], 'c1'),
			preview([], 'c2'),
			preview(['a'], 'c3'),
			preview([], null)
		]);
		render(Page);

		expect(await screen.findByText(m.rule_preview_starting())).toBeTruthy();
		await release();
		expect(await screen.findByText(looked('200', '0'))).toBeTruthy();
		await release();
		expect(await screen.findByText(looked('400', '0'))).toBeTruthy();
		await release();
		expect(await screen.findByText(looked('600', '1'))).toBeTruthy();
		expect(
			screen.getByRole('checkbox', { name: m.rule_select_document({ title: 'Auszug a' }) })
		).toBeTruthy();
		const apply = screen.getByRole('button', { name: m.rule_apply_action() });
		expect((apply as HTMLButtonElement).disabled).toBe(true);

		await release();
		await waitFor(() => expect((apply as HTMLButtonElement).disabled).toBe(false));
		expect(screen.queryByRole('button', { name: m.rule_preview_stop() })).toBeNull();
	});

	it('stops after the page in flight, also before any hit, and goes on when asked', async () => {
		const { previews, release } = heldPages([
			preview([], 'c1'),
			preview([], 'c2'),
			preview([], null)
		]);
		const user = userEvent.setup();
		render(Page);

		await user.click(await screen.findByRole('button', { name: m.rule_preview_stop() }));
		await release();
		const more = await screen.findByRole('button', { name: m.rule_preview_more() });
		expect(previews()).toBe(1);

		await user.click(more);
		await release();
		await release();
		expect(await screen.findByText(m.rule_preview_nothing())).toBeTruthy();
		expect(previews()).toBe(3);
		// Nothing to choose: no bar.
		expect(screen.queryByRole('button', { name: m.rule_apply_action() })).toBeNull();
	});

	it.each([
		['at the problem', m.retry, []],
		['at the problem, what was loaded kept', m.retry, ['a']],
		['in the bar, what was loaded kept', m.rule_preview_more, ['a']]
	])('goes on after a page that failed: %s', async (_, button, before) => {
		const failed = () => problem(500, { detail: 'boom' });
		const { api } = heldPages([], {
			'POST /api/v1/rules/r1/apply/preview': inTurn(
				() => preview(before, 'c1'),
				failed,
				failed,
				() => preview(['b'], null)
			)
		});
		render(Page);
		// The first try fails again.
		for (const requests of [2, 3]) {
			expect((await screen.findByRole('alert')).textContent).toContain('boom');
			expect(calls(api).filter((call) => call.endsWith('/apply/preview'))).toHaveLength(requests);
			await userEvent.click(await screen.findByRole('button', { name: button() }));
		}
		expect(await chosen('b')).toBeTruthy();
		expect(await sentTo(api, 'POST /api/v1/rules/r1/apply/preview')).toMatchObject({
			cursor: 'c1'
		});
		expect(screen.getAllByRole('checkbox', { name: /Auszug/ })).toHaveLength(before.length + 1);
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('shows documents changed alike in one card, chosen and folded as one', async () => {
		const { release } = heldPages([preview(['a', 'b'], null)]);
		const user = userEvent.setup();
		render(Page);
		await release();

		const group = await screen.findByRole('checkbox', {
			name: m.rule_group_choose({ documents: bulkDocuments(2) })
		});
		const rows = ['a', 'b'].map((id) =>
			screen.getByRole('checkbox', { name: m.rule_select_document({ title: `Auszug ${id}` }) })
		);
		expect(rows.every((row) => (row as HTMLInputElement).checked)).toBe(true);
		await user.click(group);
		expect(rows.some((row) => (row as HTMLInputElement).checked)).toBe(false);
		await user.click(group);
		expect(rows.every((row) => (row as HTMLInputElement).checked)).toBe(true);

		await user.click(screen.getByRole('button', { name: m.rule_group_fold() }));
		expect(
			screen.queryByRole('checkbox', { name: m.rule_select_document({ title: 'Auszug a' }) })
		).toBeNull();
		expect(screen.getByRole('button', { name: m.rule_group_unfold() })).toBeTruthy();
	});

	it('takes a document whose value it would replace only once one says so at it', async () => {
		const page = preview(['a', 'b'], null);
		page.items[1].conflicts = [
			{ field: 'contact', kind: 'conflict', reason: 'has another contact', reasons: [] }
		];
		const { api, release } = heldPages([page], {
			'POST /api/v1/rules/r1/apply': () => problem(500, { detail: 'boom' })
		});
		const user = userEvent.setup();
		render(Page);
		await release();
		// Not chosen with the others, but by its own box, which names what it gives up.
		await chosen('a');
		expect(screen.getByText(m.selection_selected({ count: '1' }))).toBeTruthy();
		expect(
			screen.queryByRole('checkbox', { name: m.rule_select_document({ title: 'Auszug b' }) })
		).toBeNull();
		const accept = screen.getByRole('checkbox', { name: m.rule_accept_conflict() });
		expect((accept as HTMLInputElement).checked).toBe(false);
		// Nor does its row stand out like that of one chosen.
		const look = (title: string) => screen.getByText(title).closest('li')!.className;
		expect(look('Auszug b')).not.toBe(look('Auszug a'));
		const sent = async () => {
			const before = calls(api).length;
			await user.click(screen.getByRole('button', { name: m.rule_apply_action() }));
			await waitFor(() =>
				expect(calls(api).slice(before)).toContain('POST /api/v1/rules/r1/apply')
			);
			await settled(api);
			return sentTo(api, 'POST /api/v1/rules/r1/apply');
		};
		expect(await sent()).toMatchObject({ document_ids: ['a'], accept_conflicts: [] });
		await user.click(accept);
		expect(screen.getByText(m.selection_selected({ count: '2' }))).toBeTruthy();
		expect(look('Auszug b')).toBe(look('Auszug a'));
		expect(await sent()).toMatchObject({ document_ids: ['a', 'b'], accept_conflicts: ['b'] });
	});

	it('names each tag the rule adds', async () => {
		const page = preview(['a'], null);
		page.items[0].changes = ['Haushalt', 'Steuer'].map((tag) => ({
			field: 'tags',
			old: null,
			new: tag
		}));
		const { release } = heldPages([page]);
		render(Page);
		await release();
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		expect(screen.getByText('Steuer')).toBeTruthy();
	});

	it('keeps the application in the link and says what it waits for', async () => {
		const { release } = heldPages([preview(['a'], null)], {
			'POST /api/v1/rules/r1/apply': () => application('queued'),
			'GET /api/v1/rule-applications/a1': () => application('queued'),
			'GET /api/v1/jobs/summary': () =>
				jobsSummaryOf(
					{ 'pipeline.node': { running: 1, due: 2 }, 'rules.apply': { due: 1 } },
					{ last_started_at: new Date().toISOString(), now: new Date().toISOString() }
				)
		});
		const user = userEvent.setup();
		render(Page);

		await release();
		const apply = await screen.findByRole('button', { name: m.rule_apply_action() });
		await waitFor(() => expect((apply as HTMLButtonElement).disabled).toBe(false));
		await user.click(apply);

		expect(await screen.findByText(m.rule_apply_waiting())).toBeTruthy();
		// Shown in the bar, and said to a screen reader in the region that stays.
		const ahead = await screen.findAllByText(new RegExp(m.rule_apply_ahead({ count: '3' })));
		expect(ahead).toHaveLength(2);
		expect(ahead.some((element) => element.getAttribute('aria-live') === 'polite')).toBe(true);
		expect(screen.getByRole('link', { name: m.rule_apply_jobs() })).toBeTruthy();
		expect(goto).toHaveBeenCalledWith('?application=a1', { replace: true, reset: false });
	});

	it('chooses no more documents than one application takes, and says so', async () => {
		const { api, release } = heldPages(
			[preview(['a', 'b'], 'next', 3), preview(['c', 'd', 'e'], null, 3)],
			{
				'POST /api/v1/rules/r1/apply': () => application('queued'),
				'GET /api/v1/rule-applications/a1': () => application('queued'),
				'GET /api/v1/jobs/summary': () =>
					jobsSummaryOf(
						{},
						{ last_started_at: new Date().toISOString(), now: new Date().toISOString() }
					)
			}
		);
		const user = userEvent.setup();
		render(Page);
		await release();
		await release();

		expect(await screen.findByText(m.selection_selected({ count: '3' }))).toBeTruthy();
		expect(screen.getByText(m.rule_apply_limit({ max: '3' }))).toBeTruthy();
		// "All" is as many as one application takes.
		const all = screen.getByRole('checkbox', { name: m.rule_preview_select_all() });
		expect((all as HTMLInputElement).checked).toBe(true);
		await user.click(all);
		expect(screen.getByText(m.selection_selected({ count: '0' }))).toBeTruthy();
		await user.click(all);
		expect(screen.getByText(m.selection_selected({ count: '3' }))).toBeTruthy();

		await user.click(screen.getByRole('button', { name: m.rule_apply_action() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/rules/r1/apply'));
		const sent = await sentTo(api, 'POST /api/v1/rules/r1/apply');
		expect(sent.document_ids).toEqual(['a', 'b', 'c']);
	});

	it('switches a paused rule on only once applying is taken', async () => {
		const { api, release } = heldPages([preview(['a'], null)], {
			'POST /api/v1/rules/r1/apply': inTurn(
				() =>
					problem(422, {
						detail: 'select at most 2 documents',
						code: 'rule_apply_too_many',
						params: { max: 2 }
					}),
				() => application('queued')
			),
			'GET /api/v1/rule-applications/a1': () => application('queued'),
			'GET /api/v1/jobs/summary': () => jobsSummaryOf({}),
			'PATCH /api/v1/rules/r1': () => ({ ...rule, enabled: true })
		});
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		render(Page);
		await release();
		const both = await screen.findByRole('button', { name: m.rule_switch_on_apply() });
		await waitFor(() => expect((both as HTMLButtonElement).disabled).toBe(false));
		await userEvent.click(both);

		await waitFor(() =>
			expect(failed).toHaveBeenCalledWith(m.reason_rule_apply_too_many({ max: '2' }))
		);
		expect(calls(api)).not.toContain('PATCH /api/v1/rules/r1');

		await userEvent.click(both);
		expect(await sentTo(api, 'PATCH /api/v1/rules/r1')).toEqual({ enabled: true });
		const order = calls(api).filter((call) => !call.startsWith('GET') && !call.endsWith('preview'));
		expect(order).toEqual([
			'POST /api/v1/rules/r1/apply',
			'POST /api/v1/rules/r1/apply',
			'PATCH /api/v1/rules/r1'
		]);
	});

	/** Another rule beside r1, its dry run with the one document `b`. */
	const NEXT = {
		'GET /api/v1/rules/r2': () => ({ ...rule, id: 'r2', name: 'Musterbank Konto' }),
		'POST /api/v1/rules/r2/apply/preview': () => ({ ...preview(['b'], null), rule_id: 'r2' })
	};

	it('starts anew for another rule in the address, whatever the one before still loads', async () => {
		const { api, release } = heldPages([preview(['a'], 'c1')], NEXT);
		render(Page);
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/rules/r1/apply/preview'));
		goTo('/ui/rules/r2/apply', { id: 'r2' });
		expect(await chosen('b')).toBeTruthy();
		await release();
		await settled(api);
		expect(screen.getAllByRole('checkbox', { name: /Auszug/ })).toEqual([await chosen('b')]);
	});

	it('shows no application of the rule before', async () => {
		heldPages([], {
			...NEXT,
			'GET /api/v1/rule-applications/a1': () => ({ ...application('done'), done: 1, applied: 1 })
		});
		goTo('/ui/rules/r1/apply?application=a1', { id: 'r1' });
		render(Page);
		expect(await screen.findByText(m.rule_apply_done())).toBeTruthy();
		goTo('/ui/rules/r2/apply', { id: 'r2' });
		expect(await chosen('b')).toBeTruthy();
		expect(screen.queryByText(m.rule_apply_done())).toBeNull();
	});

	it('leaves the address alone once one left, and says that the rule is applied', async () => {
		const said = vi.spyOn(toast, 'info').mockImplementation(() => '');
		const late = held();
		const { api, release } = heldPages([preview(['a'], null)], {
			'POST /api/v1/rules/r1/apply': late.route
		});
		const view = render(Page);
		await release();
		const apply = await screen.findByRole('button', { name: m.rule_apply_action() });
		await waitFor(() => expect((apply as HTMLButtonElement).disabled).toBe(false));
		await userEvent.click(apply);
		await waitFor(() => expect(late.asked).toBe(1));
		view.unmount();
		late.answer(application('queued'));
		await settled(api);
		expect(goto).not.toHaveBeenCalled();
		expect(said).toHaveBeenCalledExactlyOnceWith(m.rule_apply_running(), {
			description: rule.name
		});
		said.mockRestore();
	});

	it('shows an application it comes back to, not a new dry run', async () => {
		const { previews } = heldPages([], {
			'GET /api/v1/rule-applications/a1': () => ({
				...application('done'),
				done: 1,
				applied: 1,
				finished_at: '2026-11-02T12:00:05Z'
			})
		});
		goTo('/ui/rules/r1/apply?application=a1', { id: 'r1' });
		render(Page);

		expect(await screen.findByText(m.rule_apply_done())).toBeTruthy();
		expect(screen.getByRole('link', { name: m.rule_apply_back() })).toBeTruthy();
		expect(previews()).toBe(0);
	});

	it('says why an application failed', async () => {
		const said = vi.spyOn(toast, 'error').mockImplementation(() => '');
		heldPages([], {
			'GET /api/v1/rule-applications/a1': inTurn(
				() => application('running'),
				() => ({ ...application('failed'), error: 'boom' })
			)
		});
		goTo('/ui/rules/r1/apply?application=a1', { id: 'r1' });
		fakeTime();
		render(Page);
		await elapseUntil(() => expect(said).toHaveBeenCalled());
		expect(said).toHaveBeenCalledExactlyOnceWith(m.rule_apply_failed(), { description: 'boom' });
		await elapseUntil(() => expect(screen.getByRole('alert').textContent).toContain('boom'));
		said.mockRestore();
	});

	it('offers the details where an application passed documents by', async () => {
		const warned = vi.spyOn(toast, 'warning').mockImplementation(() => '');
		const done = {
			...application('done'),
			done: 1,
			skipped: [{ document_id: 'd1', reason: reasonOf('rule_disabled_choice') }],
			finished_at: '2026-11-02T12:00:05Z'
		};
		heldPages([], {
			'GET /api/v1/rule-applications/a1': inTurn(
				() => application('running'),
				() => done
			)
		});
		goTo('/ui/rules/r1/apply?application=a1', { id: 'r1' });
		fakeTime();
		render(Page);
		await elapseUntil(() => expect(warned).toHaveBeenCalled());
		expect(warned).toHaveBeenCalledExactlyOnceWith(m.rule_apply_done(), {
			description: applicationResult(done),
			action: { label: m.bulk_details(), onClick: expect.any(Function) }
		});
		// It shows them also once the page is left.
		cleanup();
		onTestFinished(() => skippedDialog.close());
		const { action } = warned.mock.calls[0][1] as unknown as { action: { onClick: () => void } };
		action.onClick();
		expect(skippedDialog.shown?.skipped).toEqual(done.skipped);
		warned.mockRestore();
	});

	it('runs dry anew where the address names an application of another rule', async () => {
		const { previews, release } = heldPages([preview(['a'], null)], {
			'GET /api/v1/rule-applications/a1': () => ({ ...application('done'), rule_id: 'r2' })
		});
		goTo('/ui/rules/r1/apply?application=a1', { id: 'r1' });
		render(Page);
		await release();
		expect(await chosen('a')).toBeTruthy();
		expect(previews()).toBe(1);
		expect(screen.queryByText(m.rule_apply_done())).toBeNull();
	});

	it('says right after saving that the rule was saved switched off', async () => {
		heldPages([]);
		goTo('/ui/rules/r1/apply?saved=1', { id: 'r1' });
		render(Page);
		expect(await screen.findByText(m.rule_saved_hint(), { exact: false })).toBeTruthy();
		expect(screen.queryByText(m.rule_apply_hint(), { exact: false })).toBeNull();
	});
});
