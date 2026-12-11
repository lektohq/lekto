import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { signIn } from '#lib/testing/session.ts';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import UserManage from './UserManage.svelte';
import { type Routes, fakeApi, masterData, problem } from '#lib/testing/api.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';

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
	it('shows the stored role again when the API refuses another', async () => {
		const user = userEvent.setup();
		const patches: unknown[] = [];
		serve({
			'PATCH /api/v1/users/john': async (request) => {
				patches.push(await request.json());
				return problem(422, { detail: 'no' });
			}
		});
		render(UserManage, { open: true, userId: 'john', onchanged: vi.fn() });
		const role = async () => (await screen.findByLabelText(m.user_role())) as HTMLElement;
		expect(selectedValue(await role())).toBe('user');
		await choose(user, await role(), 'admin');
		await vi.waitFor(() => expect(patches).toEqual([{ role: 'admin' }]));
		await vi.waitFor(async () => expect(selectedValue(await role())).toBe('user'));
	});

	it('shows the account in parts, each keeping what was typed', async () => {
		const user = userEvent.setup();
		render(UserManage, { open: true, userId: 'john', onchanged: vi.fn() });
		await screen.findByRole('group', { name: 'john' });
		expect(screen.getByLabelText(m.user_role())).toBeTruthy();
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
		const props = $state({ open: true, userId: 'john', onchanged: vi.fn() });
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
		render(UserManage, { open: true, userId: 'john', onchanged: vi.fn() });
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

	it('says before deleting what goes and, below it, what is kept', async () => {
		const user = userEvent.setup();
		render(UserManage, { open: true, userId: 'john', onchanged: vi.fn() });
		await user.click(await screen.findByRole('button', { name: m.user_delete() }));
		const gone = await screen.findByRole('alertdialog', {
			name: m.user_delete_named({ name: 'john' })
		});
		expect(within(gone).getByText(m.user_delete_confirm({ name: 'john' }))).toBeTruthy();
		expect(within(gone).getByText(m.user_delete_keeps({ name: 'john' }))).toBeTruthy();
	});
});
