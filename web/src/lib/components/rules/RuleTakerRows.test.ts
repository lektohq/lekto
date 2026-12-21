import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import type { UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { spaceOf } from '#lib/testing/master-data.ts';
import { optionsOf } from '#lib/testing/select.ts';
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

describe('for whom a rule of an intake channel takes', () => {
	it('offers the active users and the one already chosen, no other deactivated or deleted one', async () => {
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

	it('offers the personal space and the shared spaces the person edits', async () => {
		const member = (user_id: string, role: 'edit' | 'view') => ({ user_id, role }) as never;
		render(RuleTakerRows, {
			userId: 'u1',
			spaceId: '',
			users: USERS,
			spaces: [
				spaceOf({ id: 's1', personal_of: 'u1', members: [member('u1', 'edit')] }),
				spaceOf({ id: 's2', members: [member('u1', 'edit')] }),
				spaceOf({ id: 's3', members: [member('u1', 'view')] }),
				spaceOf({ id: 's4', members: [member('u2', 'edit')] })
			],
			space: true,
			prefix: 'mail-rule',
			onremovespace: () => {}
		});
		const offered = await optionsOf(screen.getByLabelText(m.rule_action_set_space()));
		expect(offered.map((option) => option.value)).toEqual(['', 's2']);
	});
});
