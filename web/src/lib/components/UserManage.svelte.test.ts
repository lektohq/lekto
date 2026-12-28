import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { left, openMenu } from '#lib/testing/layers.ts';
import { contactOf } from '#lib/testing/master-data.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import { accountOf, fullUserOf, linkOf, profileOf } from '#lib/testing/users.ts';
import { phone } from '#lib/phone.svelte.ts';
import { connectSession, session } from '#lib/session.svelte.ts';
import UserManage from './UserManage.svelte';
import { toast } from 'svelte-sonner';
import {
	type Route,
	type Routes,
	type Sent,
	fakeApi,
	holdReads,
	inTurn,
	masterData,
	noAnswer,
	noContent,
	problem,
	recording,
	held,
	sentTo
} from '#lib/testing/api.ts';
import type { Role } from '#lib/roles.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

/** John as the answer of a change has him: who he is, not how he signs in. */
const john = fullUserOf({ id: 'john' });
const account = accountOf(john);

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

const profile = profileOf({
	user_id: 'john',
	display_name: 'John',
	numbers: [
		{ contact_id: 'c1', kind: 'customer_number', value: 'K1', source: 'learned', topic_id: null }
	]
});

/** The API of the dialog for john: account and profile, saving either, the questions of
 * removal; `more` before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		...masterData({ contacts: [contactOf({ id: 'c1', name: 'Insurer' })] }),
		'GET /api/v1/users/john': () => account,
		'GET /api/v1/users/john/profile': () => profile,
		'PATCH /api/v1/users/john': async (request) => ({ ...john, ...(await request.json()) }),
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
		let stored: object = { roles: ['r1'] };
		serve({
			'GET /api/v1/users/john': () => ({ ...account, ...stored }),
			'PATCH /api/v1/users/john': async (request) => {
				const body = await request.json();
				patches.push(body);
				stored = { ...stored, ...body };
				return { ...john, ...stored };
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
		await waitFor(() => expect(patches).toEqual([{ roles: ['r1', 'r2'] }]));

		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
		);
		await waitFor(() => expect(patches.at(-1)).toEqual({ roles: ['r2'] }));

		await fireEvent.click(
			within(await openRoleMenu()).getByRole('menuitem', { name: new RegExp(m.role_admin()) })
		);
		await waitFor(() => expect(patches.at(-1)).toEqual({ role: 'admin' }));
		expect(await screen.findByText(m.user_roles_admin_hint())).toBeTruthy();
		await user.click(
			await screen.findByRole('button', { name: m.user_role_remove({ name: m.role_admin() }) })
		);
		await waitFor(() => expect(patches.at(-1)).toEqual({ role: 'user' }));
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
		await waitFor(() => expect(told).toHaveBeenCalledWith('no'));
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
					'PATCH /api/v1/users/john': () => ({ ...john, roles: [] })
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
		await waitFor(() =>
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
				return { ...john, ...(await request.json()), roles: stored };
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
		await waitFor(() =>
			expect(
				screen.queryByRole('button', { name: m.user_role_remove({ name: 'Master data' }) })
			).toBeNull()
		);
		expect(
			screen.getByRole('button', { name: m.user_role_remove({ name: 'Intake' }) })
		).toBeTruthy();
	});

	it('waits with the ✕ of a role until it is taken, then goes on to what adds one', async () => {
		const user = userEvent.setup();
		const saving = held();
		let stored: object = { roles: ['r1'] };
		serve({
			'GET /api/v1/users/john': () => ({ ...account, ...stored }),
			'PATCH /api/v1/users/john': async (request) => {
				await saving.route();
				stored = { ...stored, ...(await request.json()) };
				return { ...john, ...stored };
			}
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const remove = await screen.findByRole('button', {
			name: m.user_role_remove({ name: 'Master data' })
		});
		remove.focus();
		await user.keyboard('{Enter}');
		await waitFor(() => expect(saving.asked).toBe(1));
		expect(document.activeElement).toBe(remove);
		await user.keyboard('{Enter}');
		await user.click(remove);
		saving.answer();
		await waitFor(() => expect(remove.isConnected).toBe(false));
		expect(saving.asked).toBe(1);
		const add = screen.getByRole('button', { name: m.user_role() });
		expect(document.activeElement).toBe(add);
		await waitFor(() => expect(isOff(add)).toBe(false));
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
				linked_accounts: [linkOf()]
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

	it('shows at once what a question took away, before the account is read anew', async () => {
		const user = userEvent.setup();
		serve({
			'GET /api/v1/users/john': () => ({
				...account,
				totp_enabled: true,
				linked_accounts: [linkOf()]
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
			[m.user_oidc_remove(), m.user_oidc_remove_do()],
			[m.user_deactivate(), m.user_deactivate()]
		];
		await screen.findByRole('button', { name: m.user_totp_remove() });
		holdReads(fetchMock);
		for (const [open, confirm] of questions) {
			await user.click(screen.getByRole('button', { name: open }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: confirm }));
			await left('alertdialog');
			expect(screen.queryByRole('button', { name: open })).toBeNull();
		}
		expect(screen.getByText(new RegExp(m.user_totp_off()))).toBeTruthy();
		expect(screen.getByText(new RegExp(m.user_oidc_off()))).toBeTruthy();
		expect(screen.getByText(m.user_inactive())).toBeTruthy();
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
		const linked = { ...account, linked_accounts: [linkOf()] };
		await waitFor(() => expect(reads.asked).toBe(1));
		reads.answer({ ...linked, totp_enabled: true });
		for (const [open, confirm] of [
			[m.user_totp_remove(), m.user_totp_remove_do()],
			[m.user_oidc_remove(), m.user_oidc_remove_do()]
		]) {
			await user.click(await screen.findByRole('button', { name: open }));
			const ask = await screen.findByRole('alertdialog');
			await user.click(within(ask).getByRole('button', { name: confirm }));
			await left('alertdialog');
		}
		await waitFor(() => expect(reads.asked).toBe(3));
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
				() => problem(500, { detail: 'boom' }),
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
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.user_deactivate() }));
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		await user.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByRole('button', { name: m.user_activate() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
		expect(name.isConnected).toBe(true);
		expect(name.value).toBe('John Muster');
	});

	it('asks before it closes over a number changed in its part, not only over the profile', async () => {
		const user = userEvent.setup();
		const props = $state({
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		render(UserManage, props);
		await user.click(await screen.findByRole('button', { name: new RegExp(m.profile_numbers()) }));
		await user.click(await screen.findByRole('button', { name: /Insurer/ }));
		await user.click(screen.getByRole('button', { name: /K1/ }));
		await user.click(screen.getByRole('button', { name: m.number_not_mine() }));
		await user.keyboard('{Escape}');
		const ask = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		expect(props.open).toBe(true);
		await user.click(within(ask).getByRole('button', { name: m.unsaved_discard() }));
		await waitFor(() => expect(props.open).toBe(false));
	});

	it('says that the account is not theirs to manage where the API names only the person', async () => {
		// What anyone may read of another user.
		serve({
			'GET /api/v1/users/john': () => ({ id: 'john', username: 'john', active: true })
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		expect((await screen.findByRole('alert')).textContent).toContain(m.error_forbidden());
		expect(screen.queryByRole('button', { name: m.user_delete() })).toBeNull();
	});

	it('says at the field why a password is refused, then sets it and revokes the tokens as ticked', async () => {
		const user = userEvent.setup();
		const done = vi.spyOn(toast, 'success').mockImplementation(() => '');
		serve({
			'POST /api/v1/users/john/password': inTurn(
				() => problem(422, { code: 'password_too_short', params: { min: 12 } }),
				() => noContent()
			)
		});
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged: vi.fn(),
			ondeleted: vi.fn()
		});
		const field = await screen.findByLabelText<HTMLInputElement>(m.user_password_reset());
		const reset = screen.getByRole('button', { name: m.user_password_reset() });
		await user.type(field, 'short');
		await user.click(reset);
		await waitFor(() => expect(field.getAttribute('aria-invalid')).toBe('true'));
		const said = document.getElementById(field.getAttribute('aria-describedby')!);
		expect(said?.textContent?.trim()).toBe(m.reason_password_too_short({ min: '12' }));
		const RESET = 'POST /api/v1/users/john/password';
		expect(await sentTo(fetchMock, RESET)).toEqual({ password: 'short', revoke_tokens: false });

		await user.type(field, ' but longer');
		await user.click(
			screen.getByRole('checkbox', {
				name: m.password_revoke_tokens(),
				description: m.password_revoke_tokens_hint()
			})
		);
		await user.click(reset);
		await waitFor(() => expect(field.value).toBe(''));
		expect(await sentTo(fetchMock, RESET)).toEqual({
			password: 'short but longer',
			revoke_tokens: true
		});
		expect(done).toHaveBeenCalledExactlyOnceWith(m.user_password_reset_done());
		expect(field.hasAttribute('aria-invalid')).toBe(false);
	});

	/** The dialog for john, with what it tells the page around. */
	function manage() {
		const onchanged = vi.fn();
		render(UserManage, {
			open: true,
			userId: 'john',
			roles: ROLES,
			onchanged,
			ondeleted: vi.fn()
		});
		return { user: userEvent.setup(), onchanged };
	}

	it('asks before it deactivates an account, and activates it again at once', async () => {
		const sent: Sent[] = [];
		let active = true;
		let refused = true;
		serve(
			recording(
				{
					'GET /api/v1/users/john': () => ({ ...account, active }),
					'PATCH /api/v1/users/john': async (request) => {
						if (refused) return problem(409, { detail: 'changed meanwhile' });
						active = (await request.json()).active;
						return { ...john, active };
					}
				},
				sent
			)
		);
		const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const { user, onchanged } = manage();
		const changes = () => sent.filter(({ method }) => method === 'PATCH').map(({ body }) => body);
		await user.click(await screen.findByRole('button', { name: m.user_deactivate() }));
		const ask = await screen.findByRole('alertdialog', {
			name: m.user_deactivate_named({ name: 'john' })
		});
		expect(within(ask).getByText(m.user_deactivate_confirm({ name: 'john' }))).toBeTruthy();
		expect(within(ask).getByText(m.user_deactivate_rules({ name: 'john' }))).toBeTruthy();
		expect(changes()).toEqual([]);
		// Refused, the question stays, and nothing has changed.
		const confirm = within(ask).getByRole('button', { name: m.user_deactivate() });
		await user.click(confirm);
		await waitFor(() => expect(told).toHaveBeenCalledWith('changed meanwhile'));
		expect(screen.getByText(m.user_active())).toBeTruthy();
		expect(onchanged).not.toHaveBeenCalled();

		refused = false;
		await user.click(confirm);
		await left('alertdialog');
		expect(screen.getByText(m.user_inactive())).toBeTruthy();
		expect(onchanged).toHaveBeenCalledTimes(1);
		// It takes nothing away: no question.
		await user.click(screen.getByRole('button', { name: m.user_activate() }));
		expect(await screen.findByRole('button', { name: m.user_deactivate() })).toBeTruthy();
		expect(screen.queryByRole('alertdialog')).toBeNull();
		expect(changes()).toEqual([{ active: false }, { active: false }, { active: true }]);
		expect(onchanged).toHaveBeenCalledTimes(2);
	});

	it('tells the page that a second factor was removed', async () => {
		serve({
			'GET /api/v1/users/john': () => ({ ...account, totp_enabled: true }),
			'DELETE /api/v1/users/john/totp': () => noContent()
		});
		const { user, onchanged } = manage();
		await user.click(await screen.findByRole('button', { name: m.user_totp_remove() }));
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.user_totp_remove_do() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
	});

	it('tells the page of a saved profile', async () => {
		const { user, onchanged } = manage();
		await user.click(await screen.findByRole('button', { name: m.profile_title() }));
		const name = await screen.findByLabelText<HTMLInputElement>(m.profile_display_name());
		await user.type(name, ' Muster');
		await user.click(within(name.closest('form')!).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledOnce());
	});

	it('asks before it closes over a name changed in the profile', async () => {
		const { user } = manage();
		await user.click(await screen.findByRole('button', { name: m.profile_title() }));
		const name = await screen.findByLabelText<HTMLInputElement>(m.profile_display_name());
		await user.type(name, ' Muster');
		await user.keyboard('{Escape}');
		expect(await screen.findByRole('alertdialog', { name: m.unsaved_title() })).toBeTruthy();
	});

	it('says why the profile is not there', async () => {
		serve({ 'GET /api/v1/users/john/profile': () => problem(500, { detail: 'boom' }) });
		const { user } = manage();
		await user.click(await screen.findByRole('button', { name: m.profile_title() }));
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
	});

	it('sets the password exactly as typed, spaces too', async () => {
		serve({ 'POST /api/v1/users/john/password': () => noContent() });
		const { user } = manage();
		await user.type(await screen.findByLabelText(m.user_password_reset()), ' long password ');
		await user.click(screen.getByRole('button', { name: m.user_password_reset() }));
		await waitFor(async () =>
			expect(await sentTo(fetchMock, 'POST /api/v1/users/john/password')).toEqual({
				password: ' long password ',
				revoke_tokens: false
			})
		);
	});

	describe('at the own account', () => {
		const erika = fullUserOf({ id: 'erika', username: 'erika', role: 'admin' });
		const own = accountOf({ ...erika, totp_enabled: true, linked_accounts: [linkOf()] });
		const over = vi.fn();
		let sent: Sent[];

		/** The dialog of the admin's own account; `me`: who the server says is signed in then. */
		async function manageOwn(change: Route, me: Route) {
			sent = [];
			connectSession({ unauthorized: over, replaced: vi.fn() });
			const routes = {
				'GET /api/v1/users/erika': () => own,
				'GET /api/v1/users/erika/profile': () => ({ ...profile, user_id: 'erika' }),
				'PATCH /api/v1/users/erika': change,
				'GET /api/v1/auth/me': me
			};
			serve(recording(routes, sent));
			render(UserManage, {
				open: true,
				userId: 'erika',
				roles: ROLES,
				onchanged: vi.fn(),
				ondeleted: vi.fn()
			});
			await screen.findByRole('group', { name: m.user_roles() });
		}
		const changes = () => sent.filter((request) => request.method !== 'GET');

		it('asks before it gives up the role Admin, and leaves the page of the admins', async () => {
			const user = userEvent.setup();
			let gone = false;
			await manageOwn(
				() => {
					if (!gone) return problem(409, { detail: 'the last admin' });
					return { ...erika, role: 'user' };
				},
				() => meOf({ user: { id: 'erika', username: 'erika' } })
			);
			const told = vi.spyOn(toast, 'error').mockImplementation(() => '');
			await user.click(screen.getByRole('button', { name: m.user_role_remove({ name: 'Admin' }) }));
			const ask = await screen.findByRole('alertdialog', { name: m.user_own_admin() });
			expect(within(ask).getByText(m.user_own_admin_confirm())).toBeTruthy();
			expect(within(ask).getByText(m.user_own_admin_back())).toBeTruthy();
			expect(changes()).toEqual([]);
			// Refused, the question stays, and nothing has changed.
			await user.click(within(ask).getByRole('button', { name: m.user_own_admin_do() }));
			await waitFor(() => expect(told).toHaveBeenCalledWith('the last admin'));
			expect(session.isAdmin).toBe(true);
			expect(goto).not.toHaveBeenCalled();

			gone = true;
			await user.click(within(ask).getByRole('button', { name: m.user_own_admin_do() }));
			await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/'));
			expect(changes().at(-1)?.body).toEqual({ role: 'user' });
			expect(session.isAdmin).toBe(false);
			expect(over).not.toHaveBeenCalled();
		});

		it('takes nobody back who went on while the role was given up', async () => {
			const user = userEvent.setup();
			const answer = held();
			await manageOwn(answer.route, () => meOf({ user: { id: 'erika', username: 'erika' } }));
			await user.click(screen.getByRole('button', { name: m.user_role_remove({ name: 'Admin' }) }));
			const ask = await screen.findByRole('alertdialog', { name: m.user_own_admin() });
			await user.click(within(ask).getByRole('button', { name: m.user_own_admin_do() }));
			await waitFor(() => expect(answer.asked).toBe(1));
			cleanup();
			answer.answer({ ...erika, role: 'user' });
			await waitFor(() => expect(session.isAdmin).toBe(false));
			await settled();
			expect(goto).not.toHaveBeenCalled();
		});

		it('asks before it is deactivated, and goes on to the sign-in page', async () => {
			const user = userEvent.setup();
			await manageOwn(
				() => ({ ...erika, active: false }),
				() => problem(401, { detail: 'no session' })
			);
			await user.click(screen.getByRole('button', { name: m.user_deactivate() }));
			const ask = await screen.findByRole('alertdialog', { name: m.user_own_deactivate() });
			expect(within(ask).getByText(m.user_own_deactivate_confirm())).toBeTruthy();
			expect(within(ask).getByText(m.user_own_deactivate_back())).toBeTruthy();
			expect(changes()).toEqual([]);
			await user.click(within(ask).getByRole('button', { name: m.user_deactivate() }));
			await waitFor(() => expect(over).toHaveBeenCalledOnce());
			expect(changes().map((request) => request.body)).toEqual([{ active: false }]);
			expect(goto).not.toHaveBeenCalled();
			// Until the sign-in page is there: nobody is signed in, and what stands here still speaks
			// to the owner of the account.
			await settled();
			expect(session.user).toBeNull();
			const others = [m.user_deactivate_confirm({ name: 'erika' }), m.user_password_reset()];
			for (const text of others) expect(screen.queryAllByText(text)).toEqual([]);
		});

		it('leaves how one signs in to the settings', async () => {
			await manageOwn(noAnswer, noAnswer);
			expect(screen.getByText(new RegExp(m.user_oidc_on()))).toBeTruthy();
			for (const name of [
				m.user_password_reset(),
				m.user_totp_remove(),
				m.user_oidc_remove(),
				m.user_delete()
			]) {
				expect(screen.queryByRole('button', { name })).toBeNull();
			}
		});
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
