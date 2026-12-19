import { cleanup, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import type { UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { optionsOf } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import RuleTakerRows from './RuleTakerRows.svelte';

const USERS = [
	{ id: 'u1', username: 'erika', role: 'user', active: true },
	{ id: 'u2', username: 'jane', role: 'user', active: false },
	{ id: 'u3', username: 'john', role: 'user', active: false },
	{
		id: 'u4',
		username: 'mustermann',
		role: 'user',
		active: false,
		deleted_at: '2026-12-01T08:00:00Z'
	}
] as UserName[];

afterEach(() => {
	session.clear();
});

describe('for whom a rule of an intake channel takes', () => {
	it('offers the active users and the one already chosen, no other deactivated or deleted one', async () => {
		signIn('admin');
		render(RuleTakerRows, {
			userId: 'u2',
			spaceId: '',
			users: USERS,
			spaces: [],
			space: false,
			prefix: 'mail-rule',
			onremovespace: () => {}
		});
		const offered = await optionsOf(screen.getByLabelText(m.mail_rule_action_user()));
		expect(offered.map((option) => option.value)).toEqual(['u1', 'u2']);
	});

	it('offers who is no admin themselves alone, and leaves a rule for another person to an admin', async () => {
		signIn('user', { id: 'u1', username: 'erika', roles: ['manage:intake'] });
		const users = [
			...USERS,
			{ id: 'u5', username: 'max', role: 'user', active: true }
		] as UserName[];
		const rows = {
			spaceId: '',
			users,
			spaces: [],
			space: false,
			prefix: 'mail-rule',
			onremovespace: () => {}
		};
		render(RuleTakerRows, { ...rows, userId: '' });
		const mine = screen.getByLabelText(m.mail_rule_action_user());
		expect((await optionsOf(mine)).map((option) => option.value)).toEqual(['u1']);
		expect(screen.queryByText(m.intake_takes_for_admin_only())).toBeNull();
		cleanup();

		render(RuleTakerRows, { ...rows, userId: 'u5', stored: 'u5' });
		const theirs = screen.getByLabelText(m.mail_rule_action_user()) as HTMLButtonElement;
		expect(theirs.disabled).toBe(true);
		expect(screen.getByText(m.intake_takes_for_admin_only())).toBeTruthy();
	});
});
