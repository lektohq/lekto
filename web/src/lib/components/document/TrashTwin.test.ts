import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, inTurn, json, noContent, problem } from '#lib/testing/api.ts';
import { documentOf, OWNER, trashOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { signIn } from '#lib/testing/session.ts';
import { left } from '#lib/testing/layers.ts';
import { settled } from '#lib/testing/time.ts';
import TrashTwin from './TrashTwin.svelte';

const USERS = [{ id: OWNER, username: 'ben', role: 'user' }] as never[];
const OLD = documentOf({
	id: 'old',
	title: 'Mietvertrag',
	trash: trashOf({ trashed_at: '2026-12-02T10:00:00Z', purge_at: '2027-01-01T10:00:00Z' })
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
	title: 'Scan Dezember',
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

	it('says since when the old one lies there where no person put it there', async () => {
		const trash = { ...OLD.trash!, trashed_by: null };
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/old': () => ({ ...OLD, trash }) }));
		render(TrashTwin, props());
		const said = m.trash_held_anonymous({
			title: quoted('Mietvertrag'),
			date: formatDate('2026-12-02T10:00:00Z')
		});
		expect(await screen.findByText(said, { exact: false })).toBeTruthy();
	});

	it('restores the old one in its place, goes there and says that the new one is deleted', async () => {
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const onreplaced = vi.fn();
		render(TrashTwin, props({ onreplaced }));
		await userEvent.click(await screen.findByRole('button', { name: m.trash_restore_old() }));
		await waitFor(() => expect(onreplaced).toHaveBeenCalledWith('old'));
		expect(calls(api)).toContain('POST /api/v1/documents/old/restore?replacing=new');
		expect(said).toHaveBeenCalledExactlyOnceWith(
			m.trash_restored_one({ title: quoted(OLD.title) }),
			{ description: m.trash_new_deleted() }
		);
	});

	it('does one thing at a time, and says when it failed', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const restoring = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/old': () => OLD,
				'POST /api/v1/documents/old/restore': restoring.route
			})
		);
		const onreplaced = vi.fn();
		render(TrashTwin, props({ onreplaced }));
		await userEvent.click(await screen.findByRole('button', { name: m.trash_restore_old() }));
		const off = () => screen.getAllByRole('button').map(isOff);
		expect(off()).toEqual([true, true, true]);
		restoring.answer(problem(409, { detail: 'Its space is gone.' }));
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('Its space is gone.'));
		await waitFor(() => expect(off()).toEqual([false, false, false]));
		expect(onreplaced).not.toHaveBeenCalled();
	});

	it.each([
		['restored', 'POST /api/v1/documents/old/restore', () => m.trash_restore_old()],
		['discarded', 'POST /api/v1/documents/new/discard', () => m.trash_discard()]
	])('leads nobody on who left while one was %s, and says so', async (_what, call, name) => {
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const slow = held();
		api = fakeApi({ 'GET /api/v1/documents/old': () => OLD, [call]: slow.route });
		vi.stubGlobal('fetch', api);
		const [onreplaced, onleave] = [vi.fn(), vi.fn()];
		const view = render(TrashTwin, props({ onreplaced, onleave }));
		await userEvent.click(await screen.findByRole('button', { name: name() }));
		const ask = screen.queryByRole('alertdialog');
		if (ask) await userEvent.click(within(ask).getByRole('button', { name: name() }));
		await waitFor(() => expect(slow.asked).toBe(1));
		view.unmount();
		slow.answer(ask ? noContent() : { ...OLD, trash: null });
		await settled(api);
		expect(said).toHaveBeenCalledOnce();
		expect(onreplaced).not.toHaveBeenCalled();
		expect(onleave).not.toHaveBeenCalled();
	});

	it('offers to restore the old one only to who may edit it', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/documents/old': () => ({ ...OLD, access: 'read' }) })
		);
		render(TrashTwin, props());
		expect(await screen.findByText(quoted('Mietvertrag'), { exact: false })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.trash_restore_old() })).toBeNull();
		expect(screen.getByRole('button', { name: m.trash_take_in() })).toBeTruthy();
	});

	it('asks before it discards the new one for good, and leaves after the answer', async () => {
		const onleave = vi.fn();
		render(TrashTwin, props({ onleave }));
		await userEvent.click(screen.getByRole('button', { name: m.trash_discard() }));
		const dialog = await screen.findByRole('alertdialog', {
			name: m.trash_discard_title({ title: quoted('Scan Dezember') })
		});
		expect(dialog.textContent).toContain(m.trash_discard_description());
		// Nothing is deleted before the answer.
		expect(calls(api)).not.toContain('POST /api/v1/documents/new/discard');
		expect(onleave).not.toHaveBeenCalled();
		await userEvent.click(within(dialog).getByRole('button', { name: m.trash_discard() }));
		await waitFor(() => expect(onleave).toHaveBeenCalled());
		expect(calls(api)).toContain('POST /api/v1/documents/new/discard');
	});

	it('keeps the new one when the question is not confirmed', async () => {
		const onleave = vi.fn();
		render(TrashTwin, props({ onleave }));
		await userEvent.click(screen.getByRole('button', { name: m.trash_discard() }));
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await left('alertdialog');
		expect(calls(api)).not.toContain('POST /api/v1/documents/new/discard');
		expect(onleave).not.toHaveBeenCalled();
	});

	it('claims nothing of the old one while it is read or when that failed, and asks again', async () => {
		const old = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/old': inTurn(old.route, () => OLD)
			})
		);
		render(TrashTwin, props());
		expect(screen.queryByText(m.trash_held_unseen())).toBeNull();
		old.answer(problem(500, { detail: 'Busy.' }));
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.queryByText(m.trash_held_unseen())).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('button', { name: m.trash_restore_old() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says that the old one is back where it was restored meanwhile', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/documents/old': () => ({ ...OLD, trash: null }) })
		);
		render(TrashTwin, props());
		expect(
			await screen.findByText(m.trash_held_back({ title: quoted('Mietvertrag') }))
		).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.trash_restore_old() })).toBeNull();
	});

	it('says only that it lies in a space the caller does not see', async () => {
		// By its id, which the caller read it by until now, or without one.
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/old': () => problem(404) }));
		const { unmount } = render(TrashTwin, props());
		expect(await screen.findByText(m.trash_held_unseen())).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		unmount();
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
