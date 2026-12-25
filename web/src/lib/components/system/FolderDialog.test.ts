import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PathCheck } from '#lib/intake-folders.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, json, noContent, recording, type Sent } from '#lib/testing/api.ts';
import { choose } from '#lib/testing/select.ts';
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
						{ id: 'erika', username: 'erika', display_name: 'Erika', active: true },
						{ id: 'max', username: 'max', display_name: 'Max', active: true }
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

	it('forgets what a check found when the path or a target changes, as when the choice after does', async () => {
		const user = userEvent.setup();
		render(FolderDialog, { open: true, folder: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		const path = await screen.findByLabelText(m.folder_path());
		await user.type(path, '/inbox');
		const found = () => screen.queryByText(m.folder_check_made_later());
		const check = async () => {
			await user.click(screen.getByRole('button', { name: m.folder_check() }));
			expect(await screen.findByText(m.folder_check_made_later())).toBeTruthy();
		};
		await check();
		await user.type(path, '2');
		expect(found()).toBeNull();
		await check();
		await user.type(screen.getByLabelText(m.folder_failed_to()), 'x');
		expect(found()).toBeNull();
		await check();
		await choose(user, screen.getByLabelText(m.folder_after()), 'move');
		expect(found()).toBeNull();
		await check();
		await user.type(screen.getByLabelText(m.folder_move_to()), 'x');
		expect(found()).toBeNull();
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

	describe('to who manages the intake and is no admin', () => {
		beforeEach(() => {
			signIn('user', { id: 'erika', username: 'erika', roles: ['manage:intake'] });
		});

		it('shows the paths and what becomes of a file without changing them', async () => {
			const moving = { ...STORED, after: 'move' as const, move_to: '/intake/done' };
			render(FolderDialog, { open: true, folder: moving, onsaved: vi.fn(), ondeleted: vi.fn() });
			await screen.findByLabelText(m.folder_path());
			for (const label of [
				m.folder_path(),
				m.folder_after(),
				m.folder_move_to(),
				m.folder_failed_to()
			])
				expect((screen.getByLabelText(label) as HTMLInputElement).disabled, label).toBe(true);
			expect(screen.getByText(m.folder_paths_admin_only())).toBeTruthy();
		});
	});
});
