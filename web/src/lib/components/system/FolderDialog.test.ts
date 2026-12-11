import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PathCheck } from '#lib/intake-folders.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, json, noContent, recording, type Sent } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf } from '#lib/testing/system.ts';
import FolderDialog from './FolderDialog.svelte';

const sent: Sent[] = [];
const STORED = folderOf({ name: 'Scanner' });

const FOUND: PathCheck[] = [
	{
		role: 'folder',
		path: '/inbox',
		exists: true,
		readable: true,
		writable: true,
		files: 3,
		folders: 1
	},
	{
		role: 'failed_to',
		path: '/inbox/failed',
		exists: false,
		readable: false,
		writable: false,
		files: 0,
		folders: 0
	}
];

beforeEach(() => {
	signIn('admin', { id: 'erika', username: 'erika' });
	sent.length = 0;
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/users': () => [
						{ id: 'erika', username: 'erika', display_name: 'Erika', active: true }
					],
					'POST /api/v1/intake-folders/check': () => FOUND,
					'POST /api/v1/intake-folders': () => json(STORED, 201),
					[`PATCH /api/v1/intake-folders/${STORED.id}`]: () => STORED,
					[`DELETE /api/v1/intake-folders/${STORED.id}`]: () => noContent()
				},
				sent
			)
		)
	);
});

afterEach(() => {
	session.clear();
});

describe('FolderDialog', () => {
	it('checks the paths of the form and says what it found at each', async () => {
		const user = userEvent.setup();
		render(FolderDialog, { open: true, folder: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		const check = await screen.findByRole('button', { name: m.folder_check() });
		expect((check as HTMLButtonElement).disabled).toBe(true);
		await user.type(screen.getByLabelText(m.folder_path()), '/inbox');
		await user.click(check);
		expect(await screen.findByText(m.folder_check_made_later())).toBeTruthy();
		expect(sent.find((call) => call.path === '/api/v1/intake-folders/check')?.body).toEqual({
			path: '/inbox',
			after: 'delete',
			move_to: 'done',
			failed_to: 'failed'
		});
	});

	it('creates a folder with its name and path, the rest as it starts', async () => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		render(FolderDialog, { open: true, folder: null, onsaved, ondeleted: vi.fn() });
		await user.type(await screen.findByLabelText(m.field_name()), 'Scanner');
		await user.type(screen.getByLabelText(m.folder_path()), '/inbox');
		await user.click(screen.getByRole('button', { name: m.create() }));
		await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(sent.find((call) => call.path === '/api/v1/intake-folders')?.body).toMatchObject({
			name: 'Scanner',
			path: '/inbox',
			recursive: true,
			fallback: 'nothing',
			after: 'delete'
		});
	});

	it('offers to read a stored folder now', async () => {
		render(FolderDialog, { open: true, folder: STORED, onsaved: vi.fn(), ondeleted: vi.fn() });
		expect(await screen.findByRole('button', { name: m.folder_scan() })).toBeTruthy();
	});

	it('says it was deleted, not saved, when deleted from its footer', async () => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		const ondeleted = vi.fn();
		render(FolderDialog, { open: true, folder: STORED, onsaved, ondeleted });
		await user.click(
			await screen.findByRole('button', { name: m.folder_delete_title({ name: 'Scanner' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await vi.waitFor(() => expect(ondeleted).toHaveBeenCalledOnce());
		expect(onsaved).not.toHaveBeenCalled();
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			`DELETE /api/v1/intake-folders/${STORED.id}`
		);
	});
});
