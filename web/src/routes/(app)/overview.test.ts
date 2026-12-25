// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { signIn } from '#lib/testing/session.ts';
import { formatDate } from '#lib/i18n.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, inTurn, problem } from '#lib/testing/api.ts';
import Page from './+page.svelte';
import { summaryOf } from '#lib/testing/documents.ts';
import { followsReach } from '#lib/testing/reach.ts';
import { jobsSummaryOf } from '#lib/testing/system.ts';
import { proposalOf } from '#lib/testing/master-data.ts';
import type { Proposal } from '#lib/proposals.ts';

type Expected = components['schemas']['ExpectedOut'];

const series = (state: Expected['state'], changes: Partial<Expected> = {}): Expected => ({
	contact: { id: 'c1', name: 'Stadtwerke' },
	document_type: { id: 't1', name: 'Abschlag' },
	number: { kind: 'contract_number', value: 'V-1' },
	cadence: 'monthly',
	interval_days: 31,
	spread_days: 2,
	documents: 3,
	last: { id: 'd3', title: 'Abschlag September', document_date: '2026-09-15' },
	next_date: '2026-10-15',
	next_period: '2026-10',
	state,
	...changes
});

const JOBS = jobsSummaryOf(
	{
		'contacts.logo': { due: 3, failed: 2, done: 10 },
		'search.index': { running: 1, done: 40 }
	},
	{
		last_started_at: '2026-10-27T11:59:56Z',
		now: '2026-10-27T12:00:00Z',
		kept_since: '2026-10-20T12:00:00Z'
	}
);

function routes(expected: Expected[] = [], suggested = 2, proposals: Proposal[] = []) {
	return fakeApi({
		'GET /api/v1/expected': () => expected,
		'GET /api/v1/jobs/summary': () => JOBS,
		'GET /api/v1/identifiers/open/summary': () => ({ learned: 31, suggested }),
		'GET /api/v1/proposals': () => proposals,
		'GET /api/v1/inbox/summary': () => summaryOf({ review: 7 })
	});
}

afterEach(() => {
	inbox.stop();
	session.clear();
});

describe('Übersicht', () => {
	it('asks what is due for all users while an admin includes them, and only then', async () => {
		signIn('admin');
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(Page);
		await followsReach(api);
	});

	it('shows the inbox, the identifiers and the jobs to an admin', async () => {
		signIn('admin');
		vi.stubGlobal('fetch', routes());
		inbox.summary = {
			new: 3,
			review: 7,
			intervene: 2,
			processing: 1,
			done: 4,
			open: 13,
			worst_lane: 'red',
			groups: {}
		};
		render(Page);
		expect(screen.getByRole('heading', { level: 1, name: m.overview_title() })).toBeTruthy();
		const tile = screen.getByRole('region', { name: m.nav_inbox() });
		expect(tile.textContent).toContain(m.overview_lane_red({ count: '2' }));
		expect(tile.textContent).toContain(m.overview_lane_yellow({ count: '7' }));
		expect(tile.textContent).toContain(m.overview_lane_new({ count: '3' }));
		expect(within(tile).getByRole('link', { name: m.overview_inbox_go() })).toBeTruthy();
		expect(screen.getByRole('link', { name: m.overview_documents_go() }).getAttribute('href')).toBe(
			'/ui/documents'
		);

		// The suggestions alone.
		const identifiers = screen.getByRole('region', { name: m.master_identifiers() });
		expect(await within(identifiers).findByText('2')).toBeTruthy();
		expect(identifiers.textContent).toContain(m.overview_identifiers_suggestions());
		expect(identifiers.textContent).not.toContain('31');
		expect(
			within(identifiers)
				.getByRole('link', { name: m.overview_identifiers_go() })
				.getAttribute('href')
		).toBe('/ui/admin/master-data?tab=identifiers');

		const system = screen.getByRole('region', { name: m.nav_system() });
		expect(await within(system).findByText(m.overview_jobs_failed())).toBeTruthy();
		// The number and its badges, no line under them.
		expect(system.textContent).not.toContain(m.jobs_worker_active());
	});

	it('shows only the number of an empty inbox and that all runs', async () => {
		signIn('user');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/expected': () => [],
				'GET /api/v1/jobs/summary': () => ({
					...JOBS,
					kinds: jobsSummaryOf({ 'search.index': { done: 4 } }).kinds
				})
			})
		);
		inbox.summary = {
			new: 0,
			review: 0,
			intervene: 0,
			processing: 2,
			done: 4,
			open: 0,
			worst_lane: null,
			groups: {}
		};
		render(Page);
		const tile = screen.getByRole('region', { name: m.nav_inbox() });
		expect(tile.querySelector('ul')).toBeNull();
		expect(tile.querySelectorAll('p')).toHaveLength(1);
		const system = screen.getByRole('region', { name: m.nav_system() });
		expect(await within(system).findByText(m.overview_jobs_ok())).toBeTruthy();
		expect(system.querySelectorAll('p')).toHaveLength(1);
	});

	it('shows the identifiers to an admin also without suggestions', async () => {
		// Like "0 offen" in the inbox.
		signIn('admin');
		vi.stubGlobal('fetch', routes([], 0));
		const { container } = render(Page);
		const identifiers = screen.getByRole('region', { name: m.master_identifiers() });
		expect(await within(identifiers).findByText('0')).toBeTruthy();
		expect(identifiers.textContent).toContain(m.overview_identifiers_suggestions());
		// With the proposals four tiles, two by two.
		expect(screen.getByRole('region', { name: m.master_proposals() })).toBeTruthy();
		expect(container.querySelector('.lg\\:grid-cols-3')).toBeNull();
	});

	it('says that the identifiers could not be counted, and counts them on request', async () => {
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/expected': () => [],
				'GET /api/v1/jobs/summary': () => JOBS,
				'GET /api/v1/identifiers/open/summary': inTurn(
					() => problem(500, { detail: 'boom' }),
					() => ({ learned: 31, suggested: 2 })
				),
				'GET /api/v1/proposals': () => []
			})
		);
		render(Page);
		const tile = within(screen.getByRole('region', { name: m.master_identifiers() }));
		expect((await tile.findByRole('alert')).textContent).toContain('boom');
		await userEvent.click(tile.getByRole('button', { name: m.retry() }));
		expect(await tile.findByText('2')).toBeTruthy();
		expect(tile.queryByRole('alert')).toBeNull();
	});

	it('shows the open proposals by kind to who may create a kind of them', async () => {
		signIn('user', { roles: ['manage:contacts_create'] });
		vi.stubGlobal(
			'fetch',
			routes([], 0, [
				proposalOf(),
				proposalOf({ id: 'p2', name: 'Beispiel Stadtwerke' }),
				proposalOf({ id: 'p3', kind: 'document_type', name: 'Nebenkostenabrechnung' })
			])
		);
		const { container } = render(Page);
		const tile = screen.getByRole('region', { name: m.master_proposals() });
		expect(await within(tile).findByText('3')).toBeTruthy();
		expect(tile.textContent).toContain(m.overview_proposals_open());
		expect(tile.textContent).toContain(m.proposals_count_contacts({ count: '2' }));
		expect(tile.textContent).toContain(m.proposals_count_types_one());
		expect(tile.textContent).not.toContain(m.proposals_tags());
		expect(
			within(tile).getByRole('link', { name: m.overview_proposals_go() }).getAttribute('href')
		).toBe('/ui/admin/master-data?tab=proposals');
		// The inbox, the proposals and the jobs: three in a row.
		expect(screen.queryByRole('region', { name: m.master_identifiers() })).toBeNull();
		expect(container.querySelector('.lg\\:grid-cols-3')).toBeTruthy();
	});

	it('shows no proposals to who may create none', () => {
		signIn('user');
		vi.stubGlobal('fetch', routes());
		render(Page);
		expect(screen.queryByRole('region', { name: m.master_proposals() })).toBeNull();
	});

	it('breaks a tile’s title with a hyphen where it is too long, never off', () => {
		signIn('user');
		vi.stubGlobal('fetch', routes());
		render(Page);
		const title = screen
			.getByRole('region', { name: m.nav_inbox() })
			.querySelector('[data-slot="card-title"]')!;
		expect(title.className.split(' ')).toEqual(
			expect.arrayContaining(['hyphens-auto', 'break-words'])
		);
		expect(title.className.split(' ')).not.toContain('truncate');
	});

	it('says that the inbox could not be read, and reads it again on request', async () => {
		signIn('user');
		vi.stubGlobal('fetch', routes());
		// The header's counter failed and nothing was read before.
		inbox.failure = new TypeError('Failed to fetch');
		render(Page);
		const tile = screen.getByRole('region', { name: m.nav_inbox() });
		expect(within(tile).getByRole('alert').textContent).toContain(m.error_network());
		await userEvent.click(within(tile).getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(tile.textContent).toContain(m.overview_lane_yellow({ count: '7' })));
		expect(within(tile).queryByRole('alert')).toBeNull();
	});

	it('leaves the identifiers to admins', async () => {
		signIn('user');
		const api = routes();
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByText(m.overview_jobs_failed())).toBeTruthy();
		expect(screen.queryByRole('region', { name: m.master_identifiers() })).toBeNull();
		expect(calls(api).some((call) => call.includes('/identifiers/'))).toBe(false);
	});

	it('shows what is expected soon, the rest on request', async () => {
		signIn('user');
		const api = routes([
			series('overdue'),
			series('later', {
				contact: { id: 'c2', name: 'Versicherung' },
				number: null,
				cadence: 'days',
				interval_days: 14
			})
		]);
		vi.stubGlobal('fetch', api);
		render(Page);
		const overdue = await screen.findByRole('region', { name: new RegExp(m.expected_overdue()) });
		expect(within(overdue).getByText(/V-1$/)).toBeTruthy();
		expect(
			within(overdue).getByText(m.expected_next({ date: formatDate('2026-10-15') }))
		).toBeTruthy();
		// The last one's title shows it in the Beam (web/DESIGN.md, "Beam").
		expect(
			within(overdue).getByRole('button', {
				name: m.beam_open_named({ title: 'Abschlag September' })
			})
		).toBeTruthy();
		expect(within(overdue).queryByRole('link', { name: 'Abschlag September' })).toBeNull();
		expect(screen.queryByRole('region', { name: new RegExp(m.expected_later()) })).toBeNull();
		await userEvent.click(
			screen.getByRole('button', { name: m.overview_expected_more({ count: '1' }) })
		);
		const later = screen.getByRole('region', { name: new RegExp(m.expected_later()) });
		expect(
			within(later).getByText(new RegExp(m.expected_every_days({ count: '14' })))
		).toBeTruthy();
		const zone = encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone);
		expect(calls(api)).toContain(`GET /api/v1/expected?tz=${zone}`);
	});

	it('says so when there is no series', async () => {
		signIn('user');
		vi.stubGlobal('fetch', routes([]));
		render(Page);
		expect(await screen.findByText(m.expected_none())).toBeTruthy();
	});
});
