// What is expected on the overview, of the reach chosen in the user menu.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import ExpectedSection from './ExpectedSection.svelte';

type Expected = components['schemas']['ExpectedOut'];

/** The monthly bill of a contact, the next one overdue. */
const bill = (contact: string): Expected => ({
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
	state: 'overdue'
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
});
