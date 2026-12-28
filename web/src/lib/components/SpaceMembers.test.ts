import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, recording, type Sent } from '#lib/testing/api.ts';
import { spaceOf, userOf } from '#lib/testing/master-data.ts';
import { choose } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import SpaceMembers from './SpaceMembers.svelte';

const jane = { user_id: 'jane', username: 'jane', display_name: null, active: true };
const john = { user_id: 'john', username: 'john', display_name: null, active: true };
const SPACE = spaceOf({
	id: 's1',
	name: 'Haushalt',
	members: [
		{ ...john, role: 'edit' },
		{ ...jane, role: 'read' }
	]
});
const editing = (member: (typeof SPACE.members)[number]) => ({ ...member, role: 'edit' as const });
const USERS = [userOf({ id: 'john' }), userOf({ id: 'jane' }), userOf({ id: 'max' })];

const ROLES: Record<'read' | 'edit', () => string> = {
	read: m.space_role_read,
	edit: m.space_role_edit
};

let sent: Sent[];
let view: ReturnType<typeof render<typeof SpaceMembers>>;

beforeEach(() => {
	signIn('user', { id: 'john', username: 'john' });
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'PUT /api/v1/spaces/s1/members/max': () => SPACE,
					'PUT /api/v1/spaces/s1/members/jane': () => SPACE
				},
				sent
			)
		)
	);
	view = render(SpaceMembers, { open: true, space: SPACE, users: USERS, onchanged: vi.fn() });
});

afterEach(() => session.clear());

describe('the members of a space', () => {
	it.each(Object.entries(ROLES))(
		'take another one with the right named %s',
		async (role, label) => {
			const user = userEvent.setup();
			await choose(user, screen.getByLabelText(m.members_add()), 'max');
			await choose(user, screen.getByLabelText(m.members_role()), label());
			await user.click(screen.getByRole('button', { name: m.members_grant() }));
			await waitFor(() =>
				expect(sent).toEqual([
					{ method: 'PUT', path: '/api/v1/spaces/s1/members/max', body: { role } }
				])
			);
		}
	);

	it('give one who reads the right to edit, by its name', async () => {
		const user = userEvent.setup();
		await choose(
			user,
			screen.getByLabelText(m.members_role_of({ name: 'jane' })),
			m.space_role_edit()
		);
		await waitFor(() =>
			expect(sent).toEqual([
				{ method: 'PUT', path: '/api/v1/spaces/s1/members/jane', body: { role: 'edit' } }
			])
		);
	});

	it('leave the user of a personal space as they are, beside another who edits too', async () => {
		await view.rerender({
			space: { ...SPACE, personal_of: 'john', members: SPACE.members.map(editing) }
		});
		expect(screen.queryByLabelText(m.members_role_of({ name: 'john' }))).toBeNull();
		expect(screen.queryByRole('button', { name: m.members_remove({ name: 'john' }) })).toBeNull();
		expect(screen.getByLabelText(m.members_role_of({ name: 'jane' }))).toBeTruthy();
		expect(screen.getByRole('button', { name: m.members_remove({ name: 'jane' }) })).toBeTruthy();
	});
});
