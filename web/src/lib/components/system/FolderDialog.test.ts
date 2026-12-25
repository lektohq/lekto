import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { checkText, type PathCheck } from '#lib/intake-folders.ts';
import { TONE_TEXT } from '#lib/tones.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, json, noContent, problem, recording, type Sent } from '#lib/testing/api.ts';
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
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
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

describe('a stored folder in its dialog', () => {
	const open = (folder = STORED) => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		const view = render(FolderDialog, { open: true, folder, onsaved, ondeleted: vi.fn() });
		return { user, onsaved, view };
	};
	const field = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
	const save = () => screen.getByRole('button', { name: m.save() }) as HTMLButtonElement;

	it('is stored with every field as changed', async () => {
		const { user, onsaved } = open();
		await choose(user, await field(m.folder_after()), 'move');
		for (const [label, text] of [
			[m.field_name(), 'Neu'],
			[m.folder_path(), '/inbox/neu'],
			[m.folder_move_to(), 'fertig'],
			[m.folder_failed_to(), 'kaputt']
		]) {
			await user.clear(await field(label));
			await user.type(await field(label), text);
		}
		await user.click(screen.getByRole('button', { name: m.folder_part_reading() }));
		await user.click(screen.getByRole('switch', { name: m.folder_recursive_label() }));
		await choose(user, await field(m.mail_interval()), '15');
		await choose(user, await field(m.mail_fallback()), 'max');
		await user.click(save());
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(sent.find((call) => call.method === 'PATCH')?.body).toEqual({
			name: 'Neu',
			path: '/inbox/neu',
			recursive: false,
			interval_minutes: 15,
			fallback: 'everything',
			fallback_user_id: 'max',
			after: 'move',
			move_to: 'fertig',
			failed_to: 'kaputt'
		});
	});

	it('is not saved while it lacks a name', async () => {
		const { user } = open();
		await user.clear(await field(m.field_name()));
		expect(save().disabled).toBe(true);
	});

	it('is not offered to be read now while it is paused', async () => {
		open({ ...STORED, enabled: false });
		await field(m.folder_path());
		expect(screen.queryByRole('button', { name: m.folder_scan() })).toBeNull();
	});

	it('marks a path that will not do apart from one that will', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/users': () => [],
				'POST /api/v1/intake-folders/check': () => [{ ...FOUND[0], exists: false }, FOUND[1]]
			})
		);
		const { user } = open();
		await field(m.folder_path());
		await user.click(screen.getByRole('button', { name: m.folder_check() }));
		const [bad, fine] = await Promise.all(
			[{ ...FOUND[0], exists: false }, FOUND[1]].map((item) => screen.findByText(checkText(item)))
		);
		expect(bad.className).toContain('text-destructive');
		expect(fine.className).toContain(TONE_TEXT.green);
	});

	it('says why its paths could not be checked, also after an answer', async () => {
		let broken = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/users': () => [],
				'POST /api/v1/intake-folders/check': () => (broken ? problem(500) : FOUND)
			})
		);
		const { user } = open();
		await field(m.folder_path());
		const check = screen.getByRole('button', { name: m.folder_check() });
		await user.click(check);
		await screen.findByText(checkText(FOUND[0]));
		broken = true;
		await user.click(check);
		await waitFor(() => expect(screen.queryByText(checkText(FOUND[0]))).toBeNull());
		expect(screen.getByRole('status').textContent?.trim()).not.toBe('');
	});

	it('opens on the folder again after it was left on the reading', async () => {
		const { user, view } = open();
		await user.click(await screen.findByRole('button', { name: m.folder_part_reading() }));
		await view.rerender({ open: false });
		await view.rerender({ open: true });
		expect(
			await screen.findByRole('button', { name: m.folder_part_folder(), pressed: true })
		).toBeTruthy();
	});
});
