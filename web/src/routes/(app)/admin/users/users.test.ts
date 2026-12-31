import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { userLabel } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { accountOf, fullUserOf, profileOf } from '#lib/testing/users.ts';
import { session } from '#lib/session.svelte.ts';
import {
	calls,
	fakeApi,
	holdReads,
	masterData,
	noContent,
	problem,
	type Route,
	type Routes,
	sentTo
} from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { choose } from '#lib/testing/select.ts';
import { roleSummary, type Role } from '#lib/roles.ts';
import { left } from '#lib/testing/layers.ts';
import Page from './+page.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const ROLES: Role[] = [
	{
		id: 'r1',
		name: 'Master data',
		rights: ['manage:contacts', 'manage:fields_create'],
		members: ['u2'],
		created_at: '2026-12-01T09:00:00Z'
	}
];

const USERS = [
	fullUserOf({ id: 'u1', username: 'erika', display_name: 'Jane Doe', role: 'admin' }),
	fullUserOf({ id: 'u2', username: 'john', roles: ['r1'], active: false, created_at: null })
];

beforeEach(() => {
	goTo('/ui/admin/users');
	signIn('admin', { username: 'erika' });
	vi.stubGlobal(
		'fetch',
		fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () => USERS,
			'GET /api/v1/users/u2/profile': () => profileOf({ user_id: 'u2' }),
			'GET /api/v1/contacts': () => [],
			'GET /api/v1/users/u2': () => accountOf(USERS[1])
		})
	);
});

afterEach(() => {
	session.clear();
});

describe('the users', () => {
	it('are for admins alone: anyone else is told so, and nothing is asked for', async () => {
		signIn('user');
		vi.stubGlobal('fetch', fakeApi({})); // no route: a request fails the test
		render(Page);
		expect((await screen.findByRole('alert')).textContent).toContain(m.admin_only());
		// No "Try again"; the way back is the overview.
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.user_new() })).toBeNull();
	});

	it('are a list whose names open the account, a display name before the username', async () => {
		render(Page);
		const rows = await screen.findAllByRole('listitem');
		expect(screen.queryByRole('table')).toBeNull();
		expect(rows).toHaveLength(2);
		expect(within(rows[0]).getByRole('button', { name: 'Jane Doe' })).toBeTruthy();
		expect(rows[0].textContent).toContain('erika');
		expect(rows[0].textContent).toContain(m.role_admin());
		// Without a display name the username is the name.
		await userEvent.click(within(rows[1]).getByRole('button', { name: 'john' }));
		expect(await screen.findByRole('dialog')).toBeTruthy();
	});

	it('name the roles of a user who is no admin', async () => {
		render(Page);
		const rows = await screen.findAllByRole('listitem');
		expect(within(rows[1]).getByText('Master data')).toBeTruthy();
		expect(rows[1].textContent).not.toContain(m.role_user());
	});

	it('wrap the line below the name rather than cut the role and the date away', async () => {
		render(Page);
		const rows = await screen.findAllByRole('listitem');
		const line = within(rows[0]).getByText(new RegExp(m.role_admin()));
		expect(line.textContent).toContain(
			m.user_created_on({ date: formatDate(USERS[0].created_at!) })
		);
		expect(line.className).not.toContain('truncate');
	});
});

describe('a new user', () => {
	/** What is sent as `fill` filled the dialog of a new user in. */
	async function sent(fill: (field: (label: string) => HTMLElement) => Promise<void>) {
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () => USERS,
			'POST /api/v1/users': () => USERS[1]
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await userEvent.click(await screen.findByRole('button', { name: m.user_new() }));
		const dialog = await screen.findByRole('dialog');
		await fill((label) => within(dialog).getByLabelText(label));
		await userEvent.click(within(dialog).getByRole('button', { name: m.create() }));
		return sentTo(api, 'POST /api/v1/users');
	}

	it('is made with the role, the name and the password one gave', async () => {
		expect(
			await sent(async (field) => {
				await userEvent.type(field(m.login_username()), ' jane ');
				await userEvent.type(field(m.profile_display_name()), ' Jane Doe ');
				await choose(userEvent, field(m.user_role()), 'admin');
				await userEvent.type(field(m.user_start_password()), ' correct horse ');
			})
		).toEqual({
			username: 'jane',
			display_name: 'Jane Doe',
			role: 'admin',
			password: ' correct horse '
		});
	});

	it('is a user without a name or a password of their own unless one gives them', async () => {
		expect(await sent((field) => userEvent.type(field(m.login_username()), 'jane'))).toEqual({
			username: 'jane',
			role: 'user'
		});
	});
});

describe('the deleted users', () => {
	const MUSTERMANN = fullUserOf({
		id: 'u3',
		username: 'mustermann',
		display_name: 'Mustermann',
		active: false,
		deleted_at: '2026-12-11T09:00:00Z'
	});

	it('fold away apart, without an editor, and are restored after a question', async () => {
		let restored = false;
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () =>
				restored ? [...USERS, { ...MUSTERMANN, deleted_at: null }] : [...USERS, MUSTERMANN],
			'POST /api/v1/users/u3/restore': () => {
				restored = true;
				return { ...MUSTERMANN, deleted_at: null };
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const fold = await screen.findByRole('button', {
			name: new RegExp(m.users_deleted_count({ count: '1' }))
		});
		// Closed at first: only the users that are kept.
		expect(screen.getAllByRole('listitem')).toHaveLength(2);
		await userEvent.click(fold);
		const rows = screen.getAllByRole('listitem');
		expect(rows).toHaveLength(3);
		// "Gelöscht" is a state, quiet as "Deaktiviert".
		expect(within(rows[2]).getByText(m.user_deleted_badge()).className).toBe(
			within(rows[1]).getByText(m.user_inactive()).className
		);
		expect(within(rows[2]).queryByRole('button', { name: 'Mustermann' })).toBeNull();

		await userEvent.click(
			within(rows[2]).getByRole('button', { name: m.user_restore_named({ name: 'Mustermann' }) })
		);
		const dialog = await screen.findByRole('alertdialog');
		// What comes back, and below it what is to be done then.
		expect(dialog.textContent).toContain(m.user_restore_confirm({ name: 'Mustermann' }));
		expect(dialog.textContent).toContain(m.user_restore_next());
		await userEvent.click(within(dialog).getByRole('button', { name: m.user_restore() }));
		expect(calls(api)).toContain('POST /api/v1/users/u3/restore');
		// Back among the kept users, deactivated, and the fold is gone.
		expect(await screen.findByRole('button', { name: 'Mustermann' })).toBeTruthy();
		expect(
			screen.queryByRole('button', { name: new RegExp(m.users_deleted_count({ count: '1' })) })
		).toBeNull();
	});

	it('stand the last deleted first, each by their name without the mark of the deleted', async () => {
		const johndoe = {
			id: 'u4',
			username: 'johndoe',
			display_name: null,
			role: 'admin',
			active: false,
			deleted_at: '2026-11-02T08:00:00Z',
			created_at: '2026-10-03T08:00:00Z'
		};
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () => [...USERS, johndoe, MUSTERMANN]
			})
		);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.users_deleted_count({ count: '2' })) })
		);
		const rows = screen.getAllByRole('listitem').slice(2);
		expect(
			rows.map((row) => within(row).getAllByRole('button').at(-1)?.getAttribute('aria-label'))
		).toEqual([
			m.user_restore_named({ name: 'Mustermann' }),
			m.user_restore_named({ name: 'johndoe' })
		]);
		// The badge says it: the name stands without "(gelöscht)".
		expect(within(rows[0]).getByText('Mustermann')).toBeTruthy();
		expect(within(rows[1]).getByText('johndoe')).toBeTruthy();
		expect(rows[0].textContent).not.toContain(userLabel(MUSTERMANN));
	});

	it('leave the room on a phone to the name, the role and the date', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () => [...USERS, MUSTERMANN]
			})
		);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.users_deleted_count({ count: '1' })) })
		);
		const row = screen.getAllByRole('listitem')[2];
		// The restore button is small and keeps its size; on a phone its word is for a screen reader
		// and the icon alone is a finger wide.
		const restore = within(row).getByRole('button', {
			name: m.user_restore_named({ name: 'Mustermann' })
		});
		expect(restore.className).toContain('h-8');
		expect(restore.className).toContain('max-sm:w-11');
		expect(restore.className).toContain('shrink-0');
		expect(within(restore).getByText(m.user_restore()).className).toContain('max-sm:sr-only');
		// The line below the name wraps rather than cuts the role and the date away.
		const line = within(row).getByText(new RegExp(m.role_user()));
		expect(line.textContent).toContain(
			m.user_deleted_on({ date: formatDate(MUSTERMANN.deleted_at!) })
		);
		expect(line.className).not.toContain('truncate');
	});

	it('are read anew when one was restored meanwhile, and the dialog says so', async () => {
		const failed = vi.spyOn(toast, 'error');
		let restoredElsewhere = false;
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () =>
				restoredElsewhere
					? [...USERS, { ...MUSTERMANN, deleted_at: null }]
					: [...USERS, MUSTERMANN],
			'POST /api/v1/users/u3/restore': () => {
				restoredElsewhere = true;
				return problem(409, { code: 'user_not_deleted', params: { username: 'mustermann' } });
			}
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.users_deleted_count({ count: '1' })) })
		);
		await userEvent.click(
			screen.getByRole('button', { name: m.user_restore_named({ name: 'Mustermann' }) })
		);
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.user_restore() }));
		// The list is read anew: Mustermann stands among the kept users, the dialog is closed.
		expect(await screen.findByRole('button', { name: 'Mustermann' })).toBeTruthy();
		expect(calls(api).filter((call) => call === 'GET /api/v1/users')).toHaveLength(2);
		await left('alertdialog');
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Mustermann' }))
		);
		expect(failed).toHaveBeenCalledWith(m.reason_user_not_deleted({ username: 'mustermann' }));
	});

	it('keep the question open, and stay as read, where the API fails', async () => {
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () => [...USERS, MUSTERMANN],
			'POST /api/v1/users/u3/restore': () => problem(500, { detail: 'boom' })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.users_deleted_count({ count: '1' })) })
		);
		await userEvent.click(
			screen.getByRole('button', { name: m.user_restore_named({ name: 'Mustermann' }) })
		);
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.user_restore() }));
		await waitFor(() => expect(failed).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(dialog.dataset.state).toBe('open');
		expect(calls(api).filter((call) => call === 'GET /api/v1/users')).toHaveLength(1);
	});

	it('hand the focus to the name of the one restored, their row being gone', async () => {
		let restored = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () =>
					restored ? [...USERS, { ...MUSTERMANN, deleted_at: null }] : [...USERS, MUSTERMANN],
				'POST /api/v1/users/u3/restore': () => {
					restored = true;
					return { ...MUSTERMANN, deleted_at: null };
				}
			})
		);
		render(Page);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(m.users_deleted_count({ count: '1' })) })
		);
		await userEvent.click(
			screen.getByRole('button', { name: m.user_restore_named({ name: 'Mustermann' }) })
		);
		const dialog = await screen.findByRole('alertdialog');
		await userEvent.click(within(dialog).getByRole('button', { name: m.user_restore() }));
		const name = await screen.findByRole('button', { name: 'Mustermann' });
		await left('alertdialog');
		await waitFor(() => expect(document.activeElement).toBe(name));
	});
});

describe('while the lists load again', () => {
	/** The page at `tab` with `more` routes; once it stands, no list is answered any more. */
	async function standing(tab: 'users' | 'roles', more: Routes) {
		const user = userEvent.setup();
		const api = fakeApi({
			...masterData(),
			'GET /api/v1/roles': () => ROLES,
			'GET /api/v1/users': () => USERS,
			'GET /api/v1/users/u2': () => accountOf(USERS[1]),
			'GET /api/v1/users/u2/profile': () => profileOf({ user_id: 'u2' }),
			'GET /api/v1/users/u2/removal': () => ({ blocking_spaces: [] }),
			...more
		});
		vi.stubGlobal('fetch', api);
		goTo(`/ui/admin/users?tab=${tab}`);
		render(Page);
		await screen.findAllByRole('listitem');
		return { user, api };
	}
	const closed = async () => {
		await left('alertdialog');
		await left('dialog');
	};

	it('the dialog of a new user is closed', async () => {
		const { user, api } = await standing('users', { 'POST /api/v1/users': () => USERS[1] });
		await user.click(screen.getByRole('button', { name: m.user_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.login_username()), 'jane');
		holdReads(api);
		await user.click(dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!);
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/users'));
		await closed();
	});

	it('the dialog of the next new user is empty, without the password of the one before', async () => {
		const { user } = await standing('users', { 'POST /api/v1/users': () => USERS[1] });
		const open = async () => {
			await user.click(screen.getByRole('button', { name: m.user_new() }));
			const dialog = within(await screen.findByRole('dialog'));
			const names = [m.login_username(), m.profile_display_name(), m.user_start_password()];
			return names.map((name) => dialog.getByLabelText<HTMLInputElement>(name));
		};
		for (const field of await open()) await user.type(field, 'correct horse');
		await user.click(screen.getByRole('button', { name: m.create() }));
		await closed();
		expect((await open()).map((field) => field.value)).toEqual(['', '', '']);
	});

	it('the list stays under the problem when it cannot be read anew', async () => {
		const users = vi.fn<Route>(() => USERS);
		const { user } = await standing('users', {
			'GET /api/v1/users': users,
			'POST /api/v1/users': () => USERS[1]
		});
		const rows = screen.getAllByRole('listitem');
		await user.click(screen.getByRole('button', { name: m.user_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.login_username()), 'jane');
		users.mockImplementation(() => problem(500));
		await user.click(dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!);
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(rows.every((row) => row.isConnected)).toBe(true);
	});

	it('a deleted user is gone', async () => {
		const { user, api } = await standing('users', {
			'DELETE /api/v1/users/u2': () => noContent()
		});
		await user.click(screen.getByRole('button', { name: 'john' }));
		await user.click(await screen.findByRole('button', { name: m.user_delete() }));
		const ask = await screen.findByRole('alertdialog');
		const confirm = within(ask).getByRole('button', {
			name: m.user_delete_named({ name: 'john' })
		}) as HTMLButtonElement;
		await waitFor(() => expect(confirm.disabled).toBe(false));
		holdReads(api);
		await user.click(confirm);
		await closed();
		expect(screen.queryByRole('button', { name: 'john' })).toBeNull();
		expect(screen.getByRole('button', { name: 'Jane Doe' })).toBeTruthy();
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('button', { name: m.user_new() }))
		);
	});

	it('a changed role stands as saved, a deleted one is gone', async () => {
		const { user, api } = await standing('roles', {
			'GET /api/v1/roles/r1': () => ROLES[0],
			'PATCH /api/v1/roles/r1': async (request) => ({ ...ROLES[0], ...(await request.json()) }),
			'DELETE /api/v1/roles/r1': () => noContent()
		});
		holdReads(api, '/api/v1/roles/r1');
		await user.click(screen.getByRole('button', { name: 'Master data' }));
		const name = within(await screen.findByRole('dialog')).getByLabelText(m.field_name());
		await user.clear(name);
		await user.type(name, 'Lists');
		await user.click(screen.getByRole('button', { name: m.save() }));
		await closed();
		await user.click(screen.getByRole('button', { name: 'Lists' }));
		await user.click(
			await screen.findByRole('button', { name: m.role_delete_title({ name: 'Lists' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await closed();
		expect(screen.queryByRole('button', { name: 'Lists' })).toBeNull();
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('button', { name: m.role_new() }))
		);
	});

	it('the dialog of a new role is closed', async () => {
		const { user, api } = await standing('roles', { 'POST /api/v1/roles': () => ROLES[0] });
		await user.click(screen.getByRole('button', { name: m.role_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Intake');
		holdReads(api);
		await user.click(dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!);
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/roles'));
		await closed();
	});
});

describe('the roles', () => {
	it('start with Admin, built in, then each role with what it gives and who has it', async () => {
		// An admin who was deleted is none any more.
		const gone = { active: false, deleted_at: '2026-12-01T08:00:00Z' };
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () => [...USERS, fullUserOf({ id: 'u3', role: 'admin', ...gone })]
			})
		);
		goTo('/ui/admin/users?tab=roles');
		render(Page);
		expect(await screen.findByRole('button', { name: m.role_new() })).toBeTruthy();
		const rows = await screen.findAllByRole('listitem');
		expect(rows).toHaveLength(2);
		expect(within(rows[0]).getByText(m.role_builtin())).toBeTruthy();
		expect(rows[0].textContent).toContain(m.role_members_count_one());
		expect(within(rows[0]).queryByRole('button')).toBeNull();
		expect(within(rows[1]).getByRole('button', { name: 'Master data' })).toBeTruthy();
		expect(rows[1].textContent).toContain(
			`${roleSummary(ROLES[0].rights)} · ${m.role_members_count_one()}`
		);
		expect(screen.getByText(m.roles_without())).toBeTruthy();
	});

	it('count Admin, built in, with the roles in the tab', async () => {
		goTo('/ui/admin/users?tab=roles');
		render(Page);
		const bar = await screen.findByRole('navigation', { name: m.nav_users() });
		const [, roles] = within(bar).getAllByRole('link');
		// One role and the built-in Admin.
		expect(roles.textContent?.replace(/\s+/g, '')).toBe(`${m.user_roles()}2`);
	});

	it('are made in a dialog: a level per kind, the operation, the members', async () => {
		const user = userEvent.setup();
		const posted: unknown[] = [];
		goTo('/ui/admin/users?tab=roles');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () => [USERS[0], { ...USERS[1], active: true }],
				'POST /api/v1/roles': async (request) => {
					const body = await request.json();
					posted.push(body);
					return { id: 'r2', created_at: '2026-12-18T09:00:00Z', ...body };
				}
			})
		);
		render(Page);
		await user.click(await screen.findByRole('button', { name: m.role_new() }));
		const dialog = await screen.findByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.field_name()), 'Intake');
		const types = within(dialog).getByRole('group', { name: m.role_kind_document_types() });
		await user.click(within(types).getByRole('button', { name: m.role_level_create() }));
		const contacts = within(dialog).getByRole('group', { name: m.role_kind_contacts() });
		await user.click(within(contacts).getByRole('button', { name: m.role_level_maintain() }));
		await user.click(within(dialog).getByRole('switch', { name: m.role_op_intake() }));
		const members = within(dialog).getByRole('group', { name: m.role_members() });
		await user.click(within(members).getByRole('checkbox', { name: 'john' }));
		expect(within(dialog).getByText(m.role_admins_only())).toBeTruthy();
		// "Anlegen" names a level too: the form's own button saves.
		await user.click(dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!);
		await waitFor(() =>
			expect(posted).toEqual([
				{
					name: 'Intake',
					rights: ['manage:contacts', 'manage:document_types_create', 'manage:intake'],
					members: ['u2']
				}
			])
		);
	});

	it('show the members the identity provider gives without letting them change', async () => {
		const user = userEvent.setup();
		goTo('/ui/admin/users?tab=roles');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/users': () => [USERS[0], { ...USERS[1], roles_from_provider: true }]
			})
		);
		render(Page);
		await user.click(await screen.findByRole('button', { name: 'Master data' }));
		const dialog = await screen.findByRole('dialog');
		expect(within(dialog).getByText('john')).toBeTruthy();
		expect(within(dialog).queryByRole('checkbox', { name: 'john' })).toBeNull();
		expect(
			within(dialog).getByText(m.role_members_provider({ group: '“Master data”' }))
		).toBeTruthy();
	});

	it('keep the members the identity provider gives when others are chosen', async () => {
		const user = userEvent.setup();
		const patched: unknown[] = [];
		goTo('/ui/admin/users?tab=roles');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => ROLES,
				'GET /api/v1/roles/r1': () => ROLES[0],
				'GET /api/v1/users': () => [
					{ ...USERS[0], username: 'jane' },
					{ ...USERS[1], roles_from_provider: true },
					{ ...USERS[0], id: 'u3', username: 'max', display_name: null, role: 'user' }
				],
				'PATCH /api/v1/roles/r1': async (request) => {
					const body = await request.json();
					patched.push(body);
					return { ...ROLES[0], ...body };
				}
			})
		);
		render(Page);
		await user.click(await screen.findByRole('button', { name: 'Master data' }));
		const dialog = await screen.findByRole('dialog');
		await user.click(within(dialog).getByRole('checkbox', { name: 'max' }));
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(patched).toEqual([{ members: ['u2', 'u3'] }]));
	});

	it('offer the active users as members, and an inactive one only while it is one', async () => {
		const user = userEvent.setup();
		goTo('/ui/admin/users?tab=roles');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/roles': () => [
					ROLES[0],
					{ ...ROLES[0], id: 'r2', name: 'Other', members: [] }
				],
				'GET /api/v1/users': () => [
					USERS[0],
					// Inactive, and a member of Master data.
					USERS[1],
					{ ...USERS[1], id: 'u3', username: 'max', roles: [] }
				]
			})
		);
		render(Page);
		await user.click(await screen.findByRole('button', { name: 'Other' }));
		const other = await screen.findByRole('dialog');
		expect(within(other).getByRole('checkbox', { name: 'Jane Doe' })).toBeTruthy();
		expect(within(other).queryByRole('checkbox', { name: 'john' })).toBeNull();
		expect(within(other).queryByRole('checkbox', { name: 'max' })).toBeNull();
		await user.keyboard('{Escape}');
		await left('dialog');
		await user.click(screen.getByRole('button', { name: 'Master data' }));
		const held = await screen.findByRole('dialog');
		expect(within(held).getByRole('checkbox', { name: 'john' })).toBeTruthy();
		expect(within(held).queryByRole('checkbox', { name: 'max' })).toBeNull();
	});
});
