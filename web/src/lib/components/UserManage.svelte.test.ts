import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { openMenu } from '#lib/testing/layers.ts';
import { signIn } from '#lib/testing/session.ts';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import UserManage from './UserManage.svelte';
import { toast } from 'svelte-sonner';
import {
	type Routes,
	type Sent,
	fakeApi,
	holdReads,
	inTurn,
	masterData,
	noContent,
	problem,
	recording,
	held
} from '#lib/testing/api.ts';
import type { Role } from '#lib/roles.ts';
import { settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

const account = {
	id: 'john',
	username: 'john',
	role: 'user',
	active: true,
	created_at: '2026-10-01T12:00:00Z',
	has_password: true,
	totp_enabled: false,
	linked_accounts: []
};

const ROLES: Role[] = [
	{
		id: 'r1',
		name: 'Master data',
		rights: ['manage:contacts'],
		members: [],
		created_at: '2026-12-01T09:00:00Z'
	},
	{
		id: 'r2',
		name: 'Intake',
		rights: ['manage:intake'],
		members: [],
		created_at: '2026-12-01T09:00:00Z'
	}
];

/** The menu "+ Rolle" opened. */
async function openRoleMenu(): Promise<HTMLElement> {
	return openMenu(await screen.findByRole('button', { name: m.user_role() }));
}

const profile = {
	user_id: 'john',
	display_name: 'John',
	aliases: [],
	birth_date: null,
	email: null,
	identifiers: [],
	numbers: [
		{ contact_id: 'c1', kind: 'customer_number', value: 'K1', source: 'learned', topic_id: null }
	]
};

/** The API of the dialog for john: account and profile, saving either, the questions of
 * removal; `more` before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		...masterData({ contacts: [{ id: 'c1', name: 'Insurer', topic_ids: [] }] }),
		'GET /api/v1/users/john': () => account,
		'GET /api/v1/users/john/profile': () => profile,
		'PATCH /api/v1/users/john': async (request) => ({ ...account, ...(await request.json()) }),
		'PATCH /api/v1/users/john/profile': async (request) => ({
			...profile,
			...(await request.json())
		}),
		'GET /api/v1/users/john/removal': () => ({ blocking_spaces: [] }),
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	signIn('admin', { id: 'erika', username: 'erika' });
	serve();
});

afterEach(() => {
	phone.override(null);
	session.clear();
});

describe('UserManage', () => {
	it('adds and removes roles at once, Admin as the built-in one', async () => {
		const user = userEvent.setup();
		const patches: unknown[] = [];
		let stored: Record<string, unknown> = { ...account, roles: ['r1'] };
		serve({
			'GET /api/v1/users/john': () => stored,
			'PATCH /api/v1/users/john': async (request) => {
				const body = await request.json();
				patches.push(body);
				stored = { ...stored, ...body };
				return stored;
			}
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const roles = await screen.findByRole('group', { name: m.user_roles() });
		expect(within(roles).getByText('Master data')).toBeTruthy();
		expect(screen.getByText(m.user_roles_always())).toBeTruthy();

		const menu = await openRoleMenu();
		// What each role gives stands below its name.
		expect(within(menu).getByText(m.role_admin_line())).toBeTruthy();
		expect(within(menu).queryByText('Master data')).toBeNull();
		await fireEvent.click(within(menu).getByRole('menuitem', { name: /^Intake/ }));
		await vi.waitFor(() => expect(patches).toEqual([{ roles: ['r1', 'r2'] }]));

		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		);
		await vi.waitFor(() => expect(patches.at(-1)).toEqual({ roles: ['r2'] }));

		await fireEvent.click(
			within(await openRoleMenu()).getByRole('menuitem', { name: new RegExp(m.role_admin()) })
		);
		await vi.waitFor(() => expect(patches.at(-1)).toEqual({ role: 'admin' }));
		expect(await screen.findByText(m.user_roles_admin_hint())).toBeTruthy();
		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: m.role_admin() }) })
		);
		await vi.waitFor(() => expect(patches.at(-1)).toEqual({ role: 'user' }));
	});

	it('keeps the roles the identity provider gives, and still offers Admin', async () => {
		serve({
			'GET /api/v1/users/john': () => ({ ...account, roles: ['r1'], roles_from_provider: true })
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const roles = await screen.findByRole('group', { name: m.user_roles() });
		expect(within(roles).getByText('Master data')).toBeTruthy();
		expect(within(roles).getByText(m.user_roles_from_provider())).toBeTruthy();
		expect(
			screen.queryByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		).toBeNull();
		expect(screen.getByText(new RegExp(m.user_roles_provider_hint()))).toBeTruthy();
		const menu = await openRoleMenu();
		expect(within(menu).getAllByRole('menuitem')).toHaveLength(1);
	});

	it('offers no change of Admin where the identity provider gives it', async () => {
		serve({
			'GET /api/v1/users/john': () => ({
				...account,
				role: 'admin',
				roles: ['r1'],
				roles_from_provider: true,
				admin_from_provider: true
			})
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const roles = await screen.findByRole('group', { name: m.user_roles() });
		expect(within(roles).getByText(m.role_admin())).toBeTruthy();
		expect(
			screen.queryByRole('button', { name: m.user_role_remove({ name: m.role_admin() }) })
		).toBeNull();
		expect(screen.queryByRole('button', { name: m.user_role() })).toBeNull();
	});

	it('offers no Admin to an account the identity provider does not make one', async () => {
		serve({
			'GET /api/v1/users/john': () => ({
				...account,
				roles: ['r1'],
				roles_from_provider: true,
				admin_from_provider: true
			})
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const roles = await screen.findByRole('group', { name: m.user_roles() });
		expect(within(roles).getByText('Master data')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.user_role() })).toBeNull();
	});

	it('shows the stored roles again when the API refuses a change', async () => {
		const user = userEvent.setup();
		const sent: Sent[] = [];
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const saved = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const changed = vi.fn();
		serve(
			recording(
				{
					'GET /api/v1/users/john': () => ({ ...account, roles: ['r1', 'r2'] }),
					'PATCH /api/v1/users/john': () => problem(409, { detail: 'no' })
				},
				sent
			)
		);
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: changed,
			ondeleted: vi.fn()
		});
		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: 'Intake' }) })
		);
		await vi.waitFor(() => expect(told).toHaveBeenCalledWith('no'));
		// The roles without the one removed went out, and the dialog still shows both.
		expect(sent.filter((request) => request.method === 'PATCH')).toEqual([
			{ method: 'PATCH', path: '/api/v1/users/john', body: { roles: ['r1'] } }
		]);
		expect(
			screen.getByRole('button', { name: m.user_role_remove({ name: 'Intake' }) })
		).toBeTruthy();
		expect(
			screen.getByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		).toBeTruthy();
		expect(saved).not.toHaveBeenCalled();
		expect(changed).not.toHaveBeenCalled();
	});

	it('takes one role away and gives none back that was taken away meanwhile', async () => {
		const user = userEvent.setup();
		const sent: Sent[] = [];
		serve(
			recording(
				{
					// Another admin took "Intake" away after this dialog read the account.
					'GET /api/v1/users/john': inTurn(
						() => ({ ...account, roles: ['r1', 'r2'] }),
						() => ({ ...account, roles: ['r1'] })
					),
					'PATCH /api/v1/users/john': () => ({ ...account, roles: [] })
				},
				sent
			)
		);
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		);
		await vi.waitFor(() =>
			expect(sent.filter((request) => request.method === 'PATCH')).toEqual([
				{ method: 'PATCH', path: '/api/v1/users/john', body: { roles: [] } }
			])
		);
	});

	it('reads the account again after a change and shows what the API now holds', async () => {
		const user = userEvent.setup();
		let stored = ['r1', 'r2'];
		serve({
			'GET /api/v1/users/john': () => ({ ...account, roles: stored }),
			'PATCH /api/v1/users/john': async (request) => {
				// The API keeps the role of the intake, whatever was asked.
				stored = ['r2'];
				return { ...account, ...(await request.json()), roles: stored };
			}
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		);
		await vi.waitFor(() =>
			expect(
				screen.queryByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
			).toBeNull()
		);
		expect(
			screen.getByRole('button', { name: m.user_role_remove({ name: 'Intake' }) })
		).toBeTruthy();
	});

	it('shows the account in parts, each keeping what was typed', async () => {
		const user = userEvent.setup();
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await screen.findByRole('group', { name: 'john' });
		expect(screen.getByRole('group', { name: m.user_roles() })).toBeTruthy();
		const count = await screen.findByRole('button', { name: new RegExp(m.profile_numbers()) });
		expect(count.textContent).toContain('1');

		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.profile_title()}`) }));
		const name = screen.getByLabelText(m.profile_display_name()) as HTMLInputElement;
		await user.clear(name);
		await user.type(name, 'John Example');
		await user.click(count);
		// Hidden, not gone: back on the profile, the name typed is still there.
		expect(name.closest('.hidden')).not.toBeNull();
		await user.click(screen.getByRole('button', { name: new RegExp(`^${m.profile_title()}`) }));
		expect(name.closest('.hidden')).toBeNull();
		expect(name.value).toBe('John Example');
	});

	it('is a whole screen on a phone, as every editor, closed with "Fertig"', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const props = $state({
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		render(UserManage, props);
		await screen.findByRole('group', { name: 'john' });
		const dialog = screen.getByRole('dialog');
		expect(dialog.className).toContain('h-dvh');
		// Each part saves itself: no form around them, no "Speichern" in the bar.
		expect(dialog.querySelector('form form')).toBeNull();
		const bar = dialog.firstElementChild!.firstElementChild!;
		expect(bar.textContent).toContain(m.picker_done());
		expect(bar.querySelector('button[type="submit"]')).toBeNull();
		await user.click(screen.getByRole('button', { name: m.picker_done() }));
		expect(props.open).toBe(false);
	});

	it('names the user in each question, and answers with the verb', async () => {
		const user = userEvent.setup();
		serve({
			'GET /api/v1/users/john': () => ({
				...account,
				totp_enabled: true,
				linked_accounts: [{ issuer: 'i' }]
			})
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(await screen.findByRole('button', { name: m.user_totp_remove() }));
		const factor = await screen.findByRole('alertdialog', {
			name: m.user_totp_remove_of({ name: 'john' })
		});
		expect(within(factor).getByRole('button', { name: m.user_totp_remove_do() })).toBeTruthy();
		await user.click(within(factor).getByRole('button', { name: m.cancel() }));
		await user.click(screen.getByRole('button', { name: m.user_oidc_remove() }));
		const link = await screen.findByRole('alertdialog', {
			name: m.user_oidc_remove_of({ name: 'john' })
		});
		expect(within(link).getByRole('button', { name: m.user_oidc_remove_do() })).toBeTruthy();
		await user.click(within(link).getByRole('button', { name: m.cancel() }));
		await user.click(screen.getByRole('button', { name: m.user_delete() }));
		const gone = await screen.findByRole('alertdialog', {
			name: m.user_delete_named({ name: 'john' })
		});
		expect(
			within(gone).getByRole('button', { name: m.user_delete_named({ name: 'john' }) })
		).toBeTruthy();
	});

	it('shows at once that a factor or a link is removed, before the account is read anew', async () => {
		const user = userEvent.setup();
		serve({
			'GET /api/v1/users/john': () => ({
				...account,
				totp_enabled: true,
				linked_accounts: [{ issuer: 'i' }]
			}),
			'DELETE /api/v1/users/john/totp': () => noContent(),
			'DELETE /api/v1/users/john/oidc': () => ({ removed: 1 })
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const questions = [
			[m.user_totp_remove(), m.user_totp_remove_do()],
			[m.user_oidc_remove(), m.user_oidc_remove_do()]
		];
		await screen.findByRole('button', { name: m.user_totp_remove() });
		holdReads(fetchMock);
		for (const [open, confirm] of questions) {
			await user.click(screen.getByRole('button', { name: open }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: confirm }));
			await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
			expect(screen.queryByRole('button', { name: open })).toBeNull();
		}
		expect(screen.getByText(new RegExp(m.user_totp_off()))).toBeTruthy();
		expect(screen.getByText(new RegExp(m.user_oidc_off()))).toBeTruthy();
	});

	it('keeps the account of the newest read when an earlier answer comes last', async () => {
		const user = userEvent.setup();
		const reads = held();
		serve({
			'GET /api/v1/users/john': reads.route,
			'DELETE /api/v1/users/john/totp': () => noContent(),
			'DELETE /api/v1/users/john/oidc': () => ({ removed: 1 })
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const linked = { ...account, linked_accounts: [{ issuer: 'i' }] };
		await vi.waitFor(() => expect(reads.asked).toBe(1));
		reads.answer({ ...linked, totp_enabled: true });
		for (const [open, confirm] of [
			[m.user_totp_remove(), m.user_totp_remove_do()],
			[m.user_oidc_remove(), m.user_oidc_remove_do()]
		]) {
			await user.click(await screen.findByRole('button', { name: open }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: confirm }));
			await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		}
		await vi.waitFor(() => expect(reads.asked).toBe(3));
		reads.answer(account, 2);
		reads.answer(linked, 1); // read before the link was removed
		await settled();
		expect(screen.queryByRole('button', { name: m.user_oidc_remove() })).toBeNull();
	});

	it('keeps the account and what was typed when the account cannot be read anew', async () => {
		const user = userEvent.setup();
		serve({
			'GET /api/v1/users/john': inTurn(
				() => account,
				() => problem(503, { detail: 'boom' }),
				() => ({ ...account, active: false })
			)
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(await screen.findByRole('button', { name: m.profile_title() }));
		const name = await screen.findByLabelText<HTMLInputElement>(m.profile_display_name());
		await user.type(name, ' Muster');
		await user.click(screen.getByRole('button', { name: m.user_tab_account() }));
		await user.click(screen.getByRole('button', { name: m.user_deactivate() }));
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		await user.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('button', { name: m.user_activate() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		expect(name.isConnected).toBe(true);
		expect(name.value).toBe('John Muster');
	});

	it('says before deleting what goes and, below it, what is kept', async () => {
		const user = userEvent.setup();
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(await screen.findByRole('button', { name: m.user_delete() }));
		const gone = await screen.findByRole('alertdialog', {
			name: m.user_delete_named({ name: 'john' })
		});
		expect(within(gone).getByText(m.user_delete_confirm({ name: 'john' }))).toBeTruthy();
		expect(within(gone).getByText(m.user_delete_keeps({ name: 'john' }))).toBeTruthy();
	});
});
