// The open proposals on the overview: counted anew when one changes, the newest answer shown.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, problem, type Route } from '#lib/testing/api.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { proposalOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import ProposalsTile from './ProposalsTile.svelte';

/** So many open proposals of contacts. */
const open = (count: number) =>
	Array.from({ length: count }, (_, index) => proposalOf({ id: `p${index}` }));

function serve(proposals: Route) {
	const api = fakeApi({ 'GET /api/v1/proposals': proposals });
	vi.stubGlobal('fetch', api);
	return api;
}

const tile = () => within(screen.getByRole('region', { name: m.master_proposals() }));

beforeEach(() => signIn('user', { roles: ['manage:contacts_create'] }));
afterEach(() => {
	events.stop();
	session.clear();
});

describe('ProposalsTile', () => {
	it('counts anew when a proposal changes and after a break of the stream', async () => {
		const emit = streamEvents();
		serve(
			inTurn(
				() => open(3),
				() => open(5),
				() => open(4)
			)
		);
		render(ProposalsTile);
		expect(await tile().findByText('3')).toBeTruthy();
		FakeEventSource.last.onopen?.(); // the first: nothing passed unheard
		emit('proposal.changed', { proposal_id: 'p1', proposal_kind: 'contact' });
		expect(await tile().findByText('5')).toBeTruthy();
		FakeEventSource.last.onerror?.();
		FakeEventSource.last.onopen?.();
		expect(await tile().findByText('4')).toBeTruthy();
	});

	it('shows the newest count, not the one that comes last', async () => {
		const emit = streamEvents();
		const reads = held();
		serve(reads.route);
		render(ProposalsTile);
		await waitFor(() => expect(reads.asked).toBe(1));
		emit('proposal.changed', { proposal_id: 'p1', proposal_kind: 'contact' });
		await waitFor(() => expect(reads.asked).toBe(2));
		reads.answer(open(2), 1);
		expect(await tile().findByText('2')).toBeTruthy();
		reads.answer(open(3), 0);
		await settled();
		expect(tile().queryByText('3')).toBeNull();
		expect(tile().getByText('2')).toBeTruthy();
	});

	it('keeps the count below the problem when it cannot be read anew, and reads it on request', async () => {
		const emit = streamEvents();
		const api = serve(
			inTurn(
				() => open(3),
				() => problem(500, { detail: 'boom' }),
				() => open(4)
			)
		);
		render(ProposalsTile);
		expect(await tile().findByText('3')).toBeTruthy();
		emit('proposal.changed', { proposal_id: 'p1', proposal_kind: 'contact' });
		expect((await tile().findByRole('alert')).textContent).toContain('boom');
		expect(tile().getByText('3')).toBeTruthy();
		await userEvent.click(tile().getByRole('button', { name: m.retry() }));
		expect(await tile().findByText('4')).toBeTruthy();
		expect(tile().queryByRole('alert')).toBeNull();
		expect(calls(api)).toHaveLength(3);
	});
});
