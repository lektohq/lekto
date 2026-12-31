// The jobs on the overview: what failed, whether a worker takes them, and asked again meanwhile.
import { render, screen, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { jobsSummaryOf } from '#lib/testing/system.ts';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';
import SystemTile from './SystemTile.svelte';

const FAILED = jobsSummaryOf({ 'contacts.logo': { failed: 2, done: 10 } });

function serve(summary: Route) {
	const api = fakeApi({ 'GET /api/v1/jobs/summary': summary });
	vi.stubGlobal('fetch', api);
	return api;
}

const tile = () => within(screen.getByRole('region', { name: m.nav_system() }));

beforeEach(() => signIn('user'));
afterEach(() => session.clear());

describe('SystemTile', () => {
	it('says that no worker takes jobs where some are due and none was started for a while', async () => {
		serve(() =>
			jobsSummaryOf({ 'search.index': { due: 3 } }, { last_started_at: '2026-10-24T11:50:00Z' })
		);
		render(SystemTile);
		expect(await tile().findByText(m.jobs_worker_stale())).toBeTruthy();
		expect(tile().queryByText(m.overview_jobs_ok())).toBeNull();
	});

	it('names each kind of which some failed with how many, and no other', async () => {
		serve(() =>
			jobsSummaryOf({ 'contacts.logo': { failed: 2, done: 10 }, 'search.index': { done: 40 } })
		);
		render(SystemTile);
		await tile().findByText(m.overview_jobs_failed());
		const kind = m.job_kind_contacts_logo();
		expect(
			tile()
				.getAllByRole('listitem')
				.map((item) => item.textContent?.trim())
		).toEqual([m.overview_failed_kind({ kind, count: formatNumber(2) })]);
	});

	it('asks again every half minute, and no more once it is left', async () => {
		fakeTime();
		const api = serve(() => FAILED);
		const { unmount } = render(SystemTile);
		await elapseUntil(() => expect(tile().getByText('2')).toBeTruthy());
		expect(calls(api)).toHaveLength(1);
		await elapse(30_000);
		expect(calls(api)).toHaveLength(2);
		unmount();
		await elapse(120_000);
		expect(calls(api)).toHaveLength(2);
	});

	it('asks nothing while the tab is hidden', async () => {
		fakeTime();
		const api = serve(() => FAILED);
		render(SystemTile);
		await elapseUntil(() => expect(tile().getByText('2')).toBeTruthy());
		vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		document.dispatchEvent(new Event('visibilitychange'));
		await elapse(120_000);
		expect(calls(api)).toHaveLength(1);
	});

	it('keeps what it showed below the problem of a later read, until one succeeds', async () => {
		fakeTime();
		serve(
			inTurn(
				() => FAILED,
				() => problem(500, { detail: 'boom' }),
				() => jobsSummaryOf({ 'contacts.logo': { done: 12 } })
			)
		);
		render(SystemTile);
		await elapseUntil(() => expect(tile().getByText('2')).toBeTruthy());
		await elapse(30_000);
		await elapseUntil(() => expect(tile().getByRole('alert').textContent).toContain('boom'));
		expect(tile().getByText('2')).toBeTruthy();
		await elapse(30_000);
		await elapseUntil(() => expect(tile().getByText(m.overview_jobs_ok())).toBeTruthy());
		expect(tile().queryByRole('alert')).toBeNull();
	});
});
