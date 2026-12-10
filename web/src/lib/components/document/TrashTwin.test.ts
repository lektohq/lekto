import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, json, noContent } from '#lib/testing/api.ts';
import { documentOf, OWNER } from '#lib/testing/documents.ts';
import { signIn } from '#lib/testing/session.ts';
import TrashTwin from './TrashTwin.svelte';

const USERS = [{ id: OWNER, username: 'ben', role: 'user' }] as never[];
const OLD = documentOf({
	id: 'old',
	title: 'Mietvertrag',
	trash: {
		trashed_at: '2026-12-02T10:00:00Z',
		trashed_by: OWNER,
		reason: 'deleted',
		merged_into: null,
		split_into: [],
		purge_at: '2027-01-01T10:00:00Z'
	}
});
let api: ReturnType<typeof fakeApi>;

beforeEach(() => {
	signIn('user', { id: OWNER });
	api = fakeApi({
		'GET /api/v1/documents/old': () => OLD,
		'POST /api/v1/documents/new/accept': () => json(documentOf({ id: 'new' }), 202),
		'POST /api/v1/documents/new/discard': () => noContent(),
		'POST /api/v1/documents/old/restore': () => json({ ...OLD, trash: null })
	});
	vi.stubGlobal('fetch', api);
});

afterEach(() => {
	session.clear();
});

const props = (more: Record<string, unknown> = {}) => ({
	documentId: 'new',
	twinId: 'old',
	users: USERS,
	editable: true,
	...more
});

describe('a file that lies in the trash and came in again', () => {
	it('names the old one and takes the new one in anyway', async () => {
		render(TrashTwin, props());
		const said = m.trash_held_by({
			title: quoted('Mietvertrag'),
			date: formatDate('2026-12-02T10:00:00Z'),
			name: 'ben'
		});
		expect(await screen.findByText(said, { exact: false })).toBeTruthy();
		expect(screen.getByText(m.trash_held_title())).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.trash_take_in() }));
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/documents/new/accept'));
	});

	it('restores the old one in its place, and goes there', async () => {
		const onreplaced = vi.fn();
		render(TrashTwin, props({ onreplaced }));
		await userEvent.click(await screen.findByRole('button', { name: m.trash_restore_old() }));
		await waitFor(() => expect(onreplaced).toHaveBeenCalledWith('old'));
		expect(calls(api)).toContain('POST /api/v1/documents/old/restore?replacing=new');
	});

	it('discards the new one, and leaves', async () => {
		const onleave = vi.fn();
		render(TrashTwin, props({ onleave }));
		await userEvent.click(screen.getByRole('button', { name: m.trash_discard() }));
		await waitFor(() => expect(onleave).toHaveBeenCalled());
		expect(calls(api)).toContain('POST /api/v1/documents/new/discard');
	});

	it('says only that it lies in a space the caller does not see', () => {
		render(TrashTwin, props({ twinId: null }));
		expect(screen.getByText(m.trash_held_unseen())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.trash_restore_old() })).toBeNull();
		expect(screen.getByRole('button', { name: m.trash_take_in() })).toBeTruthy();
	});

	it('offers a reader nothing to do', () => {
		render(TrashTwin, props({ twinId: null, editable: false }));
		expect(screen.queryByRole('button')).toBeNull();
	});
});
