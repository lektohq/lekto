// What is expected on the overview, of the reach chosen in the user menu.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { components } from '#lib/api/schema.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import ExpectedSection from './ExpectedSection.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

type Expected = components['schemas']['ExpectedOut'];

/** The monthly bill of a contact, the next one overdue. */
const bill = (contact: string, changes: Partial<Expected> = {}): Expected => ({
	contact: { id: contact, name: contact },
	document_type: { id: 't1', name: 'Rechnung' },
	number: null,
	cadence: 'monthly',
	interval_days: 31,
	spread_days: 2,
	documents: 3,
	last: { id: `last-${contact}`, title: 'Rechnung September', document_date: '2026-09-15' },
	next_date: '2026-10-15',
	next_period: '2026-10',
	state: 'overdue',
	...changes
});

function serve(expected: Route) {
	const api = fakeApi({ 'GET /api/v1/expected': expected });
	vi.stubGlobal('fetch', api);
	return api;
}

beforeEach(() => signIn('admin'));
afterEach(() => {
	scope.set(false);
	session.clear();
});

describe('ExpectedSection', () => {
	it('shows what belongs to the reach chosen last, not what comes last', async () => {
		const reads = held();
		const api = serve(reads.route);
		render(ExpectedSection);
		await waitFor(() => expect(reads.asked).toBe(1));
		scope.set(true);
		await waitFor(() => expect(reads.asked).toBe(2));
		expect(calls(api)[0]).not.toContain('all_users');
		expect(calls(api)[1]).toContain('all_users=true');
		reads.answer([bill('Stadtwerke Muster')], 1);
		expect(await screen.findByText(/Stadtwerke Muster/)).toBeTruthy();
		reads.answer([bill('Muster Versicherung')], 0);
		await settled();
		expect(screen.queryByText(/Muster Versicherung/)).toBeNull();
		expect(screen.getByText(/Stadtwerke Muster/)).toBeTruthy();
	});

	it('keeps what it showed below the problem of another read, and reads again on request', async () => {
		serve(
			inTurn(
				() => [bill('Muster Versicherung')],
				() => problem(500, { detail: 'boom' }),
				() => [bill('Stadtwerke Muster')]
			)
		);
		render(ExpectedSection);
		expect(await screen.findByText(/Muster Versicherung/)).toBeTruthy();
		scope.set(true);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		expect(screen.getByText(/Muster Versicherung/)).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByText(/Stadtwerke Muster/)).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says that nothing is due soon where all that is expected is further off', async () => {
		serve(
			inTurn(
				() => [bill('Muster Versicherung')],
				() => [{ ...bill('Muster Bank'), state: 'later' }]
			)
		);
		render(ExpectedSection);
		expect(await screen.findByText(/Muster Versicherung/)).toBeTruthy();
		expect(screen.queryByText(m.overview_expected_nothing_soon())).toBeNull();
		scope.set(true);
		expect(await screen.findByText(m.overview_expected_nothing_soon())).toBeTruthy();
	});

	it('says how often, for when and what came last, of each in its own words', async () => {
		serve(() => [
			bill('Stadtwerke Muster'),
			bill('Musterverein', {
				state: 'soon',
				cadence: 'weekly',
				interval_days: 7,
				last: { id: 'last-letter', title: 'Rundschreiben', document_date: '2026-10-08' }
			}),
			bill('Muster Versicherung', { state: 'ended', next_period: null })
		]);
		render(ExpectedSection);
		const section = async (title: string) =>
			(await screen.findByRole('region', { name: new RegExp(title) })).textContent;
		const next = m.expected_next({ date: formatDate('2026-10-15') });
		const overdue = await section(m.expected_overdue());
		expect(overdue).toContain(`${m.expected_monthly()} · ${m.expected_spread({ count: '2' })}`);
		expect(overdue).toContain(`(${formatDate('2026-09-15')})`);
		expect(overdue).toContain(m.expected_for({ period: '2026-10' }));
		expect(overdue).toContain(next);
		expect(await section(m.expected_soon())).toContain(m.expected_weekly());

		// The Beam goes through the last document of each that stands there.
		await userEvent.click(
			screen.getByRole('button', { name: m.beam_open_named({ title: 'Rundschreiben' }) })
		);
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			state: { beam: { ids: ['last-Stadtwerke Muster', 'last-letter'], index: 1 } }
		});

		await userEvent.click(
			screen.getByRole('button', { name: m.overview_expected_more({ count: '1' }) })
		);
		const ended = await section(m.expected_ended());
		expect(ended).toContain(m.expected_was({ date: formatDate('2026-10-15') }));
		expect(ended).not.toContain(next);
		await userEvent.click(screen.getByRole('button', { name: m.overview_expected_less() }));
		expect(screen.queryByRole('region', { name: new RegExp(m.expected_ended()) })).toBeNull();
	});
});
