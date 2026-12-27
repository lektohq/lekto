// The tab "Jobs": counts, the jobs as a table with pages, the failed ones tried again by an admin.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Job } from '#lib/jobs.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { formatDuration } from '#lib/duration.ts';
import { calls, fakeApi, held, inTurn, problem } from '#lib/testing/api.ts';
import { documentOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { takeFromMenu } from '#lib/testing/layers.ts';
import { choose } from '#lib/testing/select.ts';
import JobsTab from './JobsTab.svelte';
import { jobsSummaryOf } from '#lib/testing/system.ts';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';

const summary = jobsSummaryOf({
	'contacts.logo': { failed: 1, done: 41 },
	'pipeline.node': { running: 1, due: 3, failed: 1, done: 900 }
});

function job(overrides: Partial<Job>): Job {
	return {
		id: 'j1',
		kind: 'pipeline.node',
		state: 'running',
		attempts: 1,
		run_at: '2026-10-24T11:59:00Z',
		started_at: '2026-10-24T11:59:46Z',
		finished_at: null,
		document: { id: 'd1', title: 'Stadtwerke – Abschlag' },
		document_hidden: false,
		node: 'ocr',
		contact: null,
		error: null,
		retry: null,
		...overrides
	};
}

const failedStep = job({
	id: 'f1',
	state: 'failed',
	finished_at: '2026-10-24T09:12:00Z',
	error: 'page 3 unreadable',
	retry: 'document'
});
const failedLogo = job({
	id: 'f2',
	kind: 'contacts.logo',
	state: 'failed',
	node: null,
	document: null,
	contact: 'Stadtwerke',
	finished_at: '2026-10-24T09:12:00Z',
	error: 'timeout',
	retry: 'job'
});

/** No durations measured yet. */
const noDurations = () => ({ kinds: [], since: '2026-10-17T12:00:00Z' });

/** How long the 900 steps of a pipeline took. */
const NODE_DURATIONS = {
	kind: 'pipeline.node',
	count: 900,
	wait_median_ms: 360000,
	wait_p90_ms: 900000,
	run_median_ms: 9000,
	run_p90_ms: 41000
};

/** The day the jobs are kept since, as the tab writes it. */
const KEPT_SINCE = 'Oct 17, 2026';

function routes() {
	return fakeApi({
		'GET /api/v1/jobs/summary': () => summary,
		'GET /api/v1/jobs/durations': () => ({ ...noDurations(), kinds: [NODE_DURATIONS] }),
		'GET /api/v1/jobs': (_request, url) =>
			url.searchParams.getAll('state').includes('failed')
				? { items: [failedStep, failedLogo], total: 2, next_offset: null }
				: {
						items: [job({}), job({ id: 'j2', document: null, document_hidden: true })],
						total: 4,
						next_offset: 2
					},
		'POST /api/v1/jobs/f2/retry': () => ({ ...failedLogo, state: 'due', retry: null }),
		'POST /api/v1/documents/d1/retry': () => documentOf({ id: 'd1' })
	});
}

beforeEach(() => signIn('admin'));

afterEach(() => {
	session.clear();
});

describe('the jobs tab', () => {
	it('counts the jobs and lists the open ones as a table, what runs next on top', async () => {
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		expect(await screen.findByText(m.jobs_worker_active())).toBeTruthy();
		const table = await screen.findByRole('table');
		const rows = within(table).getAllByRole('row');
		expect(rows).toHaveLength(3); // the header and two jobs
		// The title shows the document in the Beam; into it from there.
		expect(
			within(rows[1]).getByRole('button', {
				name: m.beam_open_named({ title: 'Stadtwerke – Abschlag' })
			})
		).toBeTruthy();
		expect(within(rows[1]).queryByRole('link')).toBeNull();
		// A running job is a plain fact: its badge has no icon.
		const running = within(rows[1]).getByText(m.jobs_state_running());
		expect(running.closest('[data-slot="badge"]')?.querySelector('svg')).toBeNull();
		expect(within(rows[2]).getByText(m.jobs_hidden_document())).toBeTruthy();
		expect(calls(api)).toContain(
			'GET /api/v1/jobs?state=running&state=due&state=planned&offset=0&limit=25'
		);
		expect(screen.getByText(/1 – 4 (von|of) 4/)).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.jobs_retry() })).toBeNull();
	});

	it('shows as many jobs to a page as this browser last chose', async () => {
		localStorage.setItem('lekto.page-size.jobs', '100');
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await screen.findByRole('table');
		expect(calls(api)).toContain(
			'GET /api/v1/jobs?state=running&state=due&state=planned&offset=0&limit=100'
		);
	});

	it('shows as many jobs as are chosen under the list', async () => {
		const api = fakeApi({
			'GET /api/v1/jobs/summary': () => summary,
			'GET /api/v1/jobs/durations': noDurations,
			'GET /api/v1/jobs': () => ({ items: [job({})], total: 120, next_offset: null })
		});
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await takeFromMenu(
			await screen.findByRole('button', { name: m.pagination_size({ size: '25' }) }),
			m.pagination_size({ size: '50' }),
			'menuitemradio'
		);
		await waitFor(() =>
			expect(calls(api)).toContain(
				'GET /api/v1/jobs?state=running&state=due&state=planned&offset=0&limit=50'
			)
		);
	});

	it('filters by kind and turns the pages', async () => {
		const api = fakeApi({
			'GET /api/v1/jobs/summary': () => summary,
			'GET /api/v1/jobs/durations': noDurations,
			'GET /api/v1/jobs': (_request, url) => ({
				items: [job({ id: `p${url.searchParams.get('offset')}` })],
				total: 120,
				next_offset: null
			})
		});
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await screen.findByRole('table');
		await choose(
			userEvent.setup(),
			screen.getByRole('combobox', { name: m.jobs_kind() }),
			'contacts.logo'
		);
		await userEvent.click(
			await screen.findByRole('button', { name: m.pagination_page({ page: '2' }) })
		);
		expect(await screen.findByText(/26 – 50 (von|of) 120/)).toBeTruthy();
		expect(calls(api)).toContain(
			'GET /api/v1/jobs?state=running&state=due&state=planned&kind=contacts.logo&offset=25&limit=25'
		);
	});

	it('says that none is of the chosen kind, while others are there', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () =>
					jobsSummaryOf({
						'contacts.logo': {},
						'pipeline.node': { due: 3, failed: 3, done: 900 }
					}),
				'GET /api/v1/jobs/durations': () => ({ ...noDurations(), kinds: [NODE_DURATIONS] }),
				'GET /api/v1/jobs': () => ({ items: [], total: 0, next_offset: null })
			})
		);
		const user = userEvent.setup();
		render(JobsTab);
		expect(await screen.findByText(m.jobs_none_open())).toBeTruthy();
		await choose(user, screen.getByRole('combobox', { name: m.jobs_kind() }), 'contacts.logo');
		expect(await screen.findByText(m.jobs_none_open_kind())).toBeTruthy();
		expect(screen.queryByText(m.jobs_none_open())).toBeNull();
		await user.click(screen.getByRole('button', { name: new RegExp(m.jobs_view_failed()) }));
		expect(await screen.findByText(m.jobs_none_failed_kind({ date: KEPT_SINCE }))).toBeTruthy();
		await user.click(screen.getByRole('button', { name: new RegExp(m.jobs_view_done()) }));
		// The list, and below it how long each kind takes.
		await waitFor(() =>
			expect(screen.getAllByText(m.jobs_none_done_kind({ date: KEPT_SINCE }))).toHaveLength(2)
		);
		await choose(user, screen.getByRole('combobox', { name: m.jobs_kind() }), '');
		expect(await screen.findByText(m.jobs_none_done({ date: KEPT_SINCE }))).toBeTruthy();
		expect(screen.queryByText(m.jobs_none_done_kind({ date: KEPT_SINCE }))).toBeNull();
		await user.click(screen.getByRole('button', { name: new RegExp(m.jobs_view_failed()) }));
		expect(await screen.findByText(m.jobs_none_failed({ date: KEPT_SINCE }))).toBeTruthy();
	});

	it('says that the durations could not be read, not that no job was done', async () => {
		let down = true;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => summary,
				'GET /api/v1/jobs/durations': () =>
					down ? problem(500, { detail: 'boom' }) : { ...noDurations(), kinds: [NODE_DURATIONS] },
				'GET /api/v1/jobs': () => ({
					items: [job({ state: 'done', finished_at: '2026-10-24T11:59:50Z' })],
					total: 1,
					next_offset: null
				})
			})
		);
		render(JobsTab);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.jobs_view_done()) })
		);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(screen.queryByText(m.jobs_none_done({ date: KEPT_SINCE }))).toBeNull();
		down = false;
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		// The jobs, and below them how long each kind takes.
		await waitFor(() => expect(screen.getAllByRole('table')).toHaveLength(2));
		expect(within(screen.getAllByRole('table')[1]).getByText('900')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says so when another page could not be read: the rows are the old ones', async () => {
		let down = false;
		const api = fakeApi({
			'GET /api/v1/jobs/summary': () => summary,
			'GET /api/v1/jobs/durations': noDurations,
			'GET /api/v1/jobs': (_request, url) =>
				down
					? problem(500, { detail: 'boom' })
					: {
							items: [job({ id: `p${url.searchParams.get('offset')}` })],
							total: 120,
							next_offset: null
						}
		});
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await screen.findByRole('table');
		down = true;
		await userEvent.click(
			await screen.findByRole('button', { name: m.pagination_page({ page: '2' }) })
		);
		const alert = await screen.findByRole('alert');
		expect(alert.textContent).toContain('boom');
		expect(screen.getByRole('table')).toBeTruthy();
		// Trying again asks for that page, not for the first.
		down = false;
		api.mockClear();
		await userEvent.click(within(alert).getByRole('button', { name: m.retry() }));
		expect(await screen.findByText(/26 – 50 (von|of) 120/)).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		const asked = (offset: number) =>
			`GET /api/v1/jobs?state=running&state=due&state=planned&offset=${offset}&limit=25`;
		expect(calls(api)).toContain(asked(25));
		expect(calls(api)).not.toContain(asked(0));
	});

	it('says that the jobs could not be read, not that they still load', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => summary,
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => problem(500, { detail: 'boom' })
			})
		);
		render(JobsTab);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(screen.queryByText(m.loading())).toBeNull();
	});

	it('lets an admin try a failed job again, a failed step at its document', async () => {
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.jobs_view_failed()) })
		);
		const logo = (await screen.findByText('Stadtwerke')).closest('tr') as HTMLElement;
		expect(screen.getByText('timeout')).toBeTruthy();
		await userEvent.click(within(logo).getByRole('button', { name: m.jobs_retry() }));
		const step = screen.getByText('Stadtwerke – Abschlag').closest('tr') as HTMLElement;
		await userEvent.click(within(step).getByRole('button', { name: m.jobs_retry() }));
		const posts = calls(api).filter((call) => call.startsWith('POST'));
		expect(posts).toEqual(['POST /api/v1/jobs/f2/retry', 'POST /api/v1/documents/d1/retry']);
	});

	it('tries a failed job again by itself where only its document is named', async () => {
		const index = job({
			id: 'f3',
			kind: 'search.index',
			state: 'failed',
			node: null,
			finished_at: '2026-10-24T09:12:00Z',
			error: 'index away',
			retry: 'job'
		});
		const slow = held();
		const api = fakeApi({
			'GET /api/v1/jobs/summary': () => summary,
			'GET /api/v1/jobs/durations': noDurations,
			'GET /api/v1/jobs': () => ({ items: [index, failedLogo], total: 2, next_offset: null }),
			'POST /api/v1/jobs/f3/retry': slow.route
		});
		vi.stubGlobal('fetch', api);
		const done = vi.spyOn(toast, 'success').mockImplementation(() => '');
		render(JobsTab);
		const row = (await screen.findByText('Stadtwerke – Abschlag')).closest('tr') as HTMLElement;
		const buttons = () => screen.getAllByRole('button', { name: m.jobs_retry() });
		await userEvent.click(within(row).getByRole('button', { name: m.jobs_retry() }));
		await waitFor(() => expect(slow.asked).toBe(1));
		// One at a time: until its answer none can be tried again.
		expect(buttons().map(isOff)).toEqual([true, true]);
		slow.answer({ ...index, state: 'due', retry: null });
		await waitFor(() => expect(done).toHaveBeenCalledExactlyOnceWith(m.jobs_retry_queued()));
		await waitFor(() => expect(buttons().map(isOff)).toEqual([false, false]));
		expect(calls(api).filter((call) => call.startsWith('POST'))).toEqual([
			'POST /api/v1/jobs/f3/retry'
		]);
	});

	it('says why a job cannot be tried again', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => summary,
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({ items: [failedLogo], total: 1, next_offset: null }),
				'POST /api/v1/jobs/f2/retry': () => problem(409, { detail: 'boom' })
			})
		);
		const failed = vi.spyOn(toast, 'error');
		render(JobsTab);
		await userEvent.click(await screen.findByRole('button', { name: m.jobs_retry() }));
		await waitFor(() => expect(failed).toHaveBeenCalledExactlyOnceWith('boom'));
	});

	it('asks again and again while it is open, and no more once it is left', async () => {
		fakeTime();
		const api = routes();
		vi.stubGlobal('fetch', api);
		const asked = (path: string) =>
			calls(api).filter((call) => call.split('?')[0] === `GET /api/v1/jobs${path}`).length;
		const all = () => [asked(''), asked('/summary'), asked('/durations')];
		const { unmount } = render(JobsTab);
		await elapseUntil(() => expect(all()).toEqual([1, 1, 1]));
		await elapse(5000);
		expect(all()).toEqual([2, 2, 1]);
		await elapse(55_000);
		expect(all()).toEqual([13, 13, 2]);
		unmount();
		await elapse(180_000);
		expect(all()).toEqual([13, 13, 2]);
	});

	it('keeps the counts below the problem when they cannot be read anew, until they are', async () => {
		fakeTime();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': inTurn(
					() => summary,
					() => problem(500, { detail: 'boom' }),
					() => summary
				),
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({ items: [], total: 0, next_offset: null })
			})
		);
		render(JobsTab);
		const works = () => screen.getByText(m.jobs_worker_active());
		await elapseUntil(() => expect(works()).toBeTruthy());
		await elapse(5000);
		await elapseUntil(() => expect(screen.getByRole('alert').textContent).toContain('boom'));
		expect(works()).toBeTruthy();
		await elapse(5000);
		await elapseUntil(() => expect(screen.queryByRole('alert')).toBeNull());
	});

	it('shows the done jobs with their times and how long each kind takes', async () => {
		const api = fakeApi({
			'GET /api/v1/jobs/summary': () => summary,
			'GET /api/v1/jobs/durations': () => ({ ...noDurations(), kinds: [NODE_DURATIONS] }),
			'GET /api/v1/jobs': () => ({
				items: [
					job({
						id: 'd1',
						state: 'done',
						started_at: '2026-10-24T11:59:03Z',
						finished_at: '2026-10-24T11:59:05Z'
					})
				],
				total: 1,
				next_offset: null
			})
		});
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.jobs_view_done()) })
		);
		expect(await screen.findByText(m.jobs_durations_title())).toBeTruthy();
		const [jobs, kinds] = screen.getAllByRole('table');
		const cells = within(jobs)
			.getAllByRole('cell')
			.map((cell) => cell.textContent?.trim());
		// "Done" stands in a lane's tone, so an icon says it too (DESIGN.md, "Badges").
		const done = within(jobs)
			.getAllByText(m.jobs_state_done())
			.map((element) => element.closest('[data-slot="badge"]'))
			.find((badge) => badge !== null);
		expect(done?.querySelector('svg')).not.toBeNull();
		expect(cells).toContain('3s'); // waited
		expect(cells).toContain('2s'); // ran
		const times = within(within(kinds).getAllByRole('row')[1])
			.getAllByRole('cell')
			.map((cell) => cell.textContent?.trim());
		// How long they waited, ran, and nine of ten of them ran at most.
		expect(times.slice(1)).toEqual([
			'900',
			formatDuration(360),
			formatDuration(9),
			formatDuration(41)
		]);
		expect(calls(api)).toContain('GET /api/v1/jobs?state=done&offset=0&limit=25');
	});

	it('shows a user the failed jobs without errors or retries', async () => {
		signIn('user');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => summary,
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({
					items: [{ ...failedLogo, error: null, retry: null }],
					total: 1,
					next_offset: null
				})
			})
		);
		render(JobsTab);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.jobs_view_failed()) })
		);
		expect(await screen.findByText('Stadtwerke')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.jobs_retry() })).toBeNull();
		expect(screen.queryByText(m.jobs_last_error())).toBeNull();
		expect(screen.getByRole('columnheader', { name: m.jobs_col_failed_at() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.maintenance_title() })).toBeNull();
	});

	it('opens the maintenance to an admin beside the kinds', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => summary,
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({ items: [], total: 0, next_offset: null }),
				'GET /api/v1/pipeline': () => ({
					nodes: [],
					vision: null,
					logo_fetch: true,
					meaning_search: false
				})
			})
		);
		render(JobsTab);
		await userEvent.click(await screen.findByRole('button', { name: m.maintenance_title() }));
		const dialog = await screen.findByRole('dialog');
		expect(within(dialog).getByRole('heading', { name: m.maintenance_title() })).toBeTruthy();
		// The logos' jobs wait in the tab's summary: one failed, none open.
		const logos = within(dialog).getByText(m.maintenance_logos_name()).closest('li') as HTMLElement;
		expect(within(logos).getByText(m.maintenance_waiting_none())).toBeTruthy();
	});

	it('warns when jobs are due and no worker took one for a while', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => ({ ...summary, last_started_at: '2026-10-24T11:50:00Z' }),
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({ items: [], total: 0, next_offset: null })
			})
		);
		render(JobsTab);
		expect(await screen.findByText(m.jobs_worker_stale())).toBeTruthy();
	});

	it.each([
		[
			'when one was last started',
			'2026-10-24T11:57:00Z',
			m.jobs_worker_last({ ago: formatDuration(180) })
		],
		['that none ever was', null, m.jobs_worker_never()]
	])('says %s', async (_, last_started_at, said) => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/jobs/summary': () => ({ ...summary, last_started_at }),
				'GET /api/v1/jobs/durations': noDurations,
				'GET /api/v1/jobs': () => ({ items: [], total: 0, next_offset: null })
			})
		);
		render(JobsTab);
		expect((await screen.findByText(/·/)).textContent).toContain(said);
	});

	it('asks nothing while the tab is hidden', async () => {
		fakeTime();
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(JobsTab);
		await elapseUntil(() => expect(screen.getByRole('table')).toBeTruthy());
		vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		document.dispatchEvent(new Event('visibilitychange'));
		await elapse(100);
		api.mockClear();
		await elapse(120_000);
		expect(calls(api)).toEqual([]);
	});
});
