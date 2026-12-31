import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Role } from '#lib/roles.ts';
import { session } from '#lib/session.svelte.ts';
import type { Operation } from '#lib/token-rights.ts';
import { fakeApi, json, problem, recording, type Routes, type Sent } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import RoleDialog from './RoleDialog.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const ROLE: Role = {
	id: 'r1',
	name: 'Intake',
	rights: ['manage:intake'],
	members: ['john'],
	created_at: '2026-12-01T09:00:00Z'
};
const USERS = ['jane', 'john'].map((id) => ({ id, username: id, active: true }) as UserName);

beforeEach(() => signIn('admin', { id: 'erika', username: 'erika' }));
afterEach(() => session.clear());

/** The dialog of `ROLE` over an API that holds `now`, and what it sends. */
function open(now: Role, routes: Routes = {}) {
	const sent: Sent[] = [];
	const onsaved = vi.fn();
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/roles/r1': () => now,
					'PATCH /api/v1/roles/r1': async (request) => ({ ...now, ...(await request.json()) }),
					...routes
				},
				sent
			)
		)
	);
	render(RoleDialog, { open: true, role: ROLE, users: USERS, onsaved, ondeleted: vi.fn() });
	const changes = () => sent.filter((request) => request.method === 'PATCH');
	return { changes, onsaved, save: () => screen.getByRole('button', { name: m.save() }) };
}

describe('a role changed by another admin since the dialog opened', () => {
	it('is renamed without having back what was taken from it', async () => {
		const { changes, onsaved, save } = open({ ...ROLE, rights: [], members: [] });
		await userEvent.type(await screen.findByLabelText(m.field_name()), ' new');
		await userEvent.click(save());
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(changes().map((request) => request.body)).toEqual([{ name: 'Intake new' }]);
		expect(onsaved).toHaveBeenCalledWith(
			{ ...ROLE, name: 'Intake new', rights: [], members: [] },
			false
		);
	});

	it('gets another member, and none back who lost it meanwhile', async () => {
		const { changes, save } = open({ ...ROLE, members: [] });
		await userEvent.click(await screen.findByRole('checkbox', { name: 'jane' }));
		await userEvent.click(save());
		await waitFor(() => expect(changes()).toHaveLength(1));
		expect(changes()[0].body).toEqual({ members: ['jane'] });
	});

	it('is not made anew where it was deleted: the dialog says so and keeps what was typed', async () => {
		const { changes, onsaved, save } = open(ROLE, {
			'GET /api/v1/roles/r1': () => problem(404, { detail: 'gone' })
		});
		const name = await screen.findByLabelText<HTMLInputElement>(m.field_name());
		await userEvent.type(name, ' new');
		await userEvent.click(save());
		expect(await within(screen.getByRole('dialog')).findByRole('alert')).toBeTruthy();
		expect(name.value).toBe('Intake new');
		expect(changes()).toEqual([]);
		expect(onsaved).not.toHaveBeenCalled();
	});
});

describe('the dialog of a role', () => {
	const SWITCHES: Record<Operation, () => string> = {
		'manage:intake': m.role_op_intake,
		'manage:system': m.role_op_system,
		'manage:private_webhooks': m.role_op_private_webhooks
	};

	it.each(Object.entries(SWITCHES))(
		'gives a new role %s by its switch and says that it is a new one',
		async (operation, label) => {
			const sent: Sent[] = [];
			const onsaved = vi.fn();
			const made = { ...ROLE, id: 'r2', name: 'Betrieb', rights: [], members: [] };
			vi.stubGlobal(
				'fetch',
				fakeApi(recording({ 'POST /api/v1/roles': () => json(made, 201) }, sent))
			);
			render(RoleDialog, { open: true, role: null, users: USERS, onsaved, ondeleted: vi.fn() });
			await userEvent.click(screen.getByRole('switch', { name: new RegExp(`^${label()}`) }));
			await userEvent.type(screen.getByLabelText(m.field_name()), 'Betrieb{Enter}');
			await waitFor(() => expect(onsaved).toHaveBeenCalledWith(made, true));
			expect(sent.map(({ body }) => body)).toEqual([
				{ name: 'Betrieb', rights: [operation], members: [] }
			]);
		}
	);

	it('offers to delete a role there is, not one still to be made', () => {
		const props = { open: true, users: USERS, onsaved: vi.fn(), ondeleted: vi.fn() };
		const remove = () => screen.queryByText(m.delete_title());
		const { unmount } = render(RoleDialog, { ...props, role: ROLE });
		expect(remove()).not.toBeNull();
		unmount();
		render(RoleDialog, { ...props, role: null });
		expect(remove()).toBeNull();
	});
});
