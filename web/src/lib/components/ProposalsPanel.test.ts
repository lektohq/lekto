import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import type { Proposal } from '#lib/proposals.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, type Routes } from '#lib/testing/api.ts';
import { proposalOf, userOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import ProposalsPanel from './ProposalsPanel.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const USERS = [
	userOf({ id: 'u2', display_name: 'Kim Beispiel' }),
	userOf({ id: 'u3', display_name: 'Jo Muster' })
];

const TRANSIT = proposalOf({
	documents: [
		{
			document_id: 'd1',
			title: 'Rechnung Nr. 2026-0315',
			proposed_by: 'u2',
			proposed_at: '2026-12-18T09:00:00Z'
		}
	],
	documents_hidden: 1
});
const UTILITY = proposalOf({
	id: 'p2',
	name: 'Beispiel Stadtwerke',
	documents: [],
	documents_hidden: 3,
	proposed_by: ['u2', 'u3']
});
const TYPE = proposalOf({ id: 'p3', kind: 'document_type', name: 'Nebenkostenabrechnung' });

let fetchMock: ReturnType<typeof fakeApi>;

function serve(proposals: Proposal[], more: Routes = {}) {
	fetchMock = fakeApi({
		'GET /api/v1/proposals': () => proposals,
		'GET /api/v1/users': () => USERS,
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	signIn('user', { roles: ['manage:contacts_create', 'manage:document_types_create'] });
	serve([TRANSIT, UTILITY, TYPE]);
});

afterEach(() => {
	session.clear();
	phone.override(null);
	masterDataDialogs.finishAll();
});

describe('ProposalsPanel', () => {
	it('asks for the proposals once when the tab opens', async () => {
		render(ProposalsPanel);
		await screen.findByRole('table', { name: m.master_proposals() });
		await settled();
		const asked = calls(fetchMock).filter((call) => call.startsWith('GET /api/v1/proposals'));
		expect(asked).toHaveLength(1);
	});

	it('lists the open proposals with who proposed them and their documents', async () => {
		render(ProposalsPanel);
		const table = await screen.findByRole('table', { name: m.master_proposals() });
		const rows = within(table).getAllByRole('row').slice(1);
		expect(rows).toHaveLength(3);
		expect(rows[0].textContent).toContain('Muster Verkehrsbetriebe');
		expect(rows[0].textContent).toContain(m.proposal_kind_contact());
		expect(rows[0].textContent).toContain('Kim Beispiel');
		expect(rows[0].textContent).toContain(m.proposals_more_one());
		// The first document opens in the Beam, through all the readable ones.
		await userEvent.click(
			within(rows[0]).getByRole('button', {
				name: m.beam_open_named({ title: 'Rechnung Nr. 2026-0315' })
			})
		);
		expect(testPage.state.beam).toMatchObject({ ids: ['d1'], index: 0 });
		// None readable: only how many there are.
		expect(rows[1].textContent).toContain('Kim Beispiel and Jo Muster');
		expect(rows[1].textContent).toContain(m.proposals_hidden({ count: '3' }));
		expect(calls(fetchMock)).toContain('GET /api/v1/proposals?status=open');
	});

	it('narrows by the kinds the user creates, and by the search', async () => {
		const { rerender } = render(ProposalsPanel);
		const kinds = await screen.findByRole('group', { name: m.proposals_kinds_label() });
		// No tags: the user may not create them.
		expect(within(kinds).getAllByRole('button')).toHaveLength(3);
		expect(
			within(kinds).queryByRole('button', { name: new RegExp(m.proposals_tags()) })
		).toBeNull();
		await userEvent.click(
			within(kinds).getByRole('button', { name: new RegExp(m.proposals_types()) })
		);
		expect(
			screen
				.getAllByRole('row')
				.slice(1)
				.map((row) => row.textContent)
		).toEqual([expect.stringContaining('Nebenkostenabrechnung')]);
		await userEvent.click(
			within(kinds).getByRole('button', { name: new RegExp(m.proposals_all()) })
		);
		await rerender({ query: 'stadtwerke' });
		await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(2));
		await rerender({ query: 'Niemand' });
		expect(await screen.findByText(m.proposals_none_found())).toBeTruthy();
	});

	it('creates one in the dialog of its kind, named, from the proposal', async () => {
		render(ProposalsPanel);
		await userEvent.click(
			await screen.findByRole('button', {
				name: m.proposals_create_named({ name: 'Nebenkostenabrechnung' })
			})
		);
		expect(masterDataDialogs.nested).toMatchObject([
			{ kind: 'document-types', name: 'Nebenkostenabrechnung', fromProposal: 'p3' }
		]);
	});

	it('rejects one with a note to who proposed it', async () => {
		serve([TRANSIT, UTILITY, TYPE], {
			'POST /api/v1/proposals/p2/reject': () => ({
				...UTILITY,
				status: 'rejected',
				note: 'Gibt es schon.'
			})
		});
		render(ProposalsPanel);
		await userEvent.click(
			await screen.findByRole('button', {
				name: m.proposals_reject_named({ name: 'Beispiel Stadtwerke' })
			})
		);
		const dialog = await screen.findByRole('dialog', {
			name: m.proposal_reject_title({ name: 'Beispiel Stadtwerke' })
		});
		expect(dialog.textContent).toContain(
			m.proposal_reject_description({ people: 'Kim Beispiel and Jo Muster' })
		);
		await userEvent.type(within(dialog).getByLabelText(m.proposal_note()), 'Gibt es schon.');
		expect(dialog.textContent).toContain('14 / 500');
		await userEvent.click(within(dialog).getByRole('button', { name: m.proposals_reject() }));
		const sent = fetchMock.mock.calls.find(
			([request]) => new URL(request.url).pathname === '/api/v1/proposals/p2/reject'
		);
		expect(await sent?.[0].json()).toEqual({ note: 'Gibt es schon.' });
		await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(3));
	});

	it('leaves a name that exists already to be rejected, with a note that names it', async () => {
		const known = { ...UTILITY, exists: { id: 'c9', name: 'Stadtwerke Beispiel GmbH' } };
		serve([TRANSIT, known, TYPE], {
			'POST /api/v1/proposals/p2/reject': () => ({ ...known, status: 'rejected' })
		});
		render(ProposalsPanel);
		const reject = await screen.findByRole('button', {
			name: m.proposals_reject_named({ name: 'Beispiel Stadtwerke' })
		});
		const row = reject.closest('tr');
		expect(row?.textContent).toContain(m.proposals_exists({ name: 'Stadtwerke Beispiel GmbH' }));
		expect(
			screen.queryByRole('button', {
				name: m.proposals_create_named({ name: 'Beispiel Stadtwerke' })
			})
		).toBeNull();
		await userEvent.click(reject);
		const dialog = await screen.findByRole('dialog', {
			name: m.proposal_reject_title({ name: 'Beispiel Stadtwerke' })
		});
		const note = within(dialog).getByLabelText<HTMLTextAreaElement>(m.proposal_note());
		expect(note.value).toBe(m.proposal_note_exists({ name: 'Stadtwerke Beispiel GmbH' }));
		await userEvent.click(within(dialog).getByRole('button', { name: m.proposals_reject() }));
		const sent = fetchMock.mock.calls.find(
			([request]) => new URL(request.url).pathname === '/api/v1/proposals/p2/reject'
		);
		expect(await sent?.[0].json()).toEqual({
			note: m.proposal_note_exists({ name: 'Stadtwerke Beispiel GmbH' })
		});
	});

	it('says when none is open', async () => {
		serve([]);
		render(ProposalsPanel);
		expect(await screen.findByText(m.proposals_none())).toBeTruthy();
		expect(screen.queryByText(m.proposals_hint())).toBeNull();
	});

	it('shows rows on a phone: the name, its kind, who and how many, and both actions', async () => {
		phone.override(true);
		render(ProposalsPanel);
		const list = await screen.findByRole('list', { name: m.master_proposals() });
		const first = within(list).getAllByRole('listitem')[0];
		expect(first.textContent).toContain(
			`${m.proposal_kind_contact()} · Kim Beispiel · ${m.proposals_count({ count: '2' })}`
		);
		expect(
			within(first).getByRole('button', {
				name: m.proposals_create_named({ name: 'Muster Verkehrsbetriebe' })
			})
		).toBeTruthy();
		expect(
			within(first).getByRole('button', {
				name: m.proposals_reject_named({ name: 'Muster Verkehrsbetriebe' })
			})
		).toBeTruthy();
		// The shorter name of the types.
		expect(
			screen.getByRole('button', { name: new RegExp(m.proposals_types_short()) })
		).toBeTruthy();
	});
});
