// The tab "Search index": the share of documents in the index and with vectors, what is open,
// the durations, and the check of admins; without embeddings nothing of the meaning.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDuration } from '#lib/duration.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';
import SearchTab from './SearchTab.svelte';

const status = {
	documents: 3987,
	index: { documents: 3912, embedded: 3870, vectors: 20311, indexing: true, size_bytes: 412000000 },
	running: 1,
	queued: 74,
	remaining_ms: 240000,
	embedded_jobs: { count: 412, median_ms: 1800, p90_ms: 4200 },
	plain_jobs: { count: 1930, median_ms: 150, p90_ms: 400 },
	per_section_ms: 340,
	model: 'snowflake-arctic-embed2',
	dimensions: 1024,
	since: '2026-10-17T12:00:00Z'
};

beforeEach(() => signIn('admin'));

afterEach(() => {
	session.clear();
});

describe('the search index tab', () => {
	it('shows the shares, what is open and how long an indexing takes', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/search/status': () => status }));
		render(SearchTab);
		expect(await screen.findByText(m.search_writing())).toBeTruthy();
		const bars = screen.getAllByRole('meter');
		expect(bars.map((bar) => bar.getAttribute('aria-valuenow'))).toEqual(['98', '99']);
		expect(screen.getByText('snowflake-arctic-embed2')).toBeTruthy();
		expect(screen.getByText(m.search_with_embedding())).toBeTruthy();
		const open = screen.getByText(
			m.search_open_done_in({ duration: formatDuration(240) }).replace(/\s/g, ' ')
		);
		expect(open.parentElement?.textContent).toContain('75'); // running and queued
		expect(
			screen.getByText(new RegExp(m.search_per_section({ duration: formatDuration(0.34) })))
		).toBeTruthy();
	});

	it('shows nothing of the meaning without embeddings', async () => {
		// The durations of the time with embeddings are still kept.
		const plain = { ...status, model: null, dimensions: null };
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/search/status': () => plain }));
		render(SearchTab);
		expect(await screen.findByText(m.search_in_index())).toBeTruthy();
		expect(screen.queryByText(m.search_meaning())).toBeNull();
		expect(screen.queryByText(m.search_with_embedding())).toBeNull();
		expect(screen.getByText(m.search_without_embedding())).toBeTruthy();
		expect(
			screen.queryByText(new RegExp(m.search_per_section({ duration: formatDuration(0.34) })))
		).toBeNull();
		expect(screen.getAllByRole('meter')).toHaveLength(1);
	});

	it('lets an admin check the index, a user not', async () => {
		const api = fakeApi({
			'GET /api/v1/search/status': () => status,
			'POST /api/v1/search/check': () => ({
				current: 3900,
				missing: 0,
				outdated: 3,
				other_model: 9,
				extra: 0,
				took_ms: 3400
			})
		});
		vi.stubGlobal('fetch', api);
		const { unmount } = render(SearchTab);
		await userEvent.click(await screen.findByRole('button', { name: m.search_check_button() }));
		expect(await screen.findByText(m.search_check_other_model())).toBeTruthy();
		expect(screen.getByText(m.search_check_missing())).toBeTruthy();
		expect(screen.queryByText(m.search_check_extra())).toBeNull();
		expect(calls(api)).toContain('POST /api/v1/search/check');
		unmount();

		signIn('user');
		render(SearchTab);
		expect(await screen.findByText(m.search_in_index())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.search_check_button() })).toBeNull();
	});

	it('lets an admin rebuild the index after a question, a user not', async () => {
		const api = fakeApi({
			'GET /api/v1/search/status': () => ({
				...status,
				index: { ...status.index, indexing: false }
			}),
			'POST /api/v1/search/reindex': () => new Response(null, { status: 202 })
		});
		vi.stubGlobal('fetch', api);
		const { unmount } = render(SearchTab);
		await userEvent.click(await screen.findByRole('button', { name: m.search_reindex_button() }));
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.search_reindex_confirm_text());
		expect(calls(api)).not.toContain('POST /api/v1/search/reindex');
		await userEvent.click(within(dialog).getByRole('button', { name: m.search_reindex_button() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/search/reindex'));
		unmount();

		signIn('user');
		render(SearchTab);
		expect(await screen.findByText(m.search_in_index())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.search_reindex_button() })).toBeNull();
	});

	it('says so when the installation has no search', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/search/status': () =>
					problem(503, { detail: 'no search', code: 'search_not_configured' })
			})
		);
		render(SearchTab);
		expect(await screen.findByText(m.reason_search_not_configured())).toBeTruthy();
	});
});

describe('the search index tab, read again and again', () => {
	function serve(route: Route) {
		const api = fakeApi({ 'GET /api/v1/search/status': route });
		vi.stubGlobal('fetch', api);
		return api;
	}

	it('asks nothing while the tab is hidden', async () => {
		fakeTime();
		const api = serve(() => status);
		render(SearchTab);
		await elapseUntil(() => expect(screen.getByText(m.search_in_index())).toBeTruthy());
		vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		document.dispatchEvent(new Event('visibilitychange'));
		await elapse(60_000);
		expect(calls(api)).toHaveLength(1);
	});

	it('asks no more where the installation has no search', async () => {
		fakeTime();
		const api = serve(() => problem(503, { detail: 'no search', code: 'search_not_configured' }));
		render(SearchTab);
		await elapseUntil(() =>
			expect(screen.getByText(m.reason_search_not_configured())).toBeTruthy()
		);
		await elapse(60_000);
		expect(calls(api)).toHaveLength(1);
	});

	it('says that it could not be read, and reads it on request', async () => {
		serve(
			inTurn(
				() => problem(500, { detail: 'boom' }),
				() => status
			)
		);
		render(SearchTab);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByText(m.search_in_index())).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('keeps what it showed below the problem of a later read', async () => {
		fakeTime();
		serve(
			inTurn(
				() => status,
				() => problem(500, { detail: 'boom' })
			)
		);
		render(SearchTab);
		await elapseUntil(() => expect(screen.getByText(m.search_in_index())).toBeTruthy());
		await elapse(10_000);
		await elapseUntil(() => expect(screen.getByRole('alert').textContent).toContain('boom'));
		expect(screen.getByText(m.search_in_index())).toBeTruthy();
	});

	it('tells the median of an indexing, and of one job in the singular', async () => {
		serve(() => ({ ...status, plain_jobs: { count: 1, median_ms: 150, p90_ms: 400 } }));
		render(SearchTab);
		const card = async (label: string) =>
			(await screen.findByText(label)).parentElement?.textContent ?? '';
		expect(await card(m.search_with_embedding())).toContain(formatDuration(1.8));
		const one = m.search_jobs_line_one({ p90: formatDuration(0.4) });
		expect(await card(m.search_without_embedding())).toContain(one);
		const many = m.search_jobs_line({ p90: formatDuration(0.4), count: '1' });
		expect(await card(m.search_without_embedding())).not.toContain(many);
	});

	it('gives no time for what is open where none can be told', async () => {
		serve(() => ({ ...status, remaining_ms: null }));
		render(SearchTab);
		expect(await screen.findByText(m.search_open_unknown())).toBeTruthy();
	});

	it('holds the check while it runs, and offers it again after', async () => {
		const check = held();
		const api = fakeApi({
			'GET /api/v1/search/status': () => status,
			'POST /api/v1/search/check': check.route
		});
		vi.stubGlobal('fetch', api);
		render(SearchTab);
		const button = await screen.findByRole('button', { name: m.search_check_button() });
		await userEvent.click(button);
		await waitFor(() => expect(check.asked).toBe(1));
		expect(isOff(button)).toBe(true);
		check.answer({
			current: 3900,
			missing: 0,
			outdated: 0,
			other_model: 0,
			extra: 0,
			took_ms: 3400
		});
		await screen.findByText(m.search_check_current());
		await waitFor(() => expect(isOff(button)).toBe(false));
	});
});
