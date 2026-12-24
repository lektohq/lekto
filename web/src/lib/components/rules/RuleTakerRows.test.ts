import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { spaceOf, memberOf, userOf } from '#lib/testing/master-data.ts';
import { optionsOf } from '#lib/testing/select.ts';
import RuleTakerRows from './RuleTakerRows.svelte';

const USERS = [
	userOf({ id: 'u1', username: 'erika' }),
	userOf({ id: 'u2', username: 'jane', active: false }),
	userOf({ id: 'u3', username: 'john', active: false })
];

describe('for whom a rule of an intake channel takes', () => {
	it('offers the active users and the one already chosen', async () => {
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
		render(RuleTakerRows, {
			userId: 'u1',
			spaceId: '',
			users: USERS,
			spaces: [
				spaceOf({ id: 's1', personal_of: 'u1', members: [memberOf('u1')] }),
				spaceOf({ id: 's2', members: [memberOf('u1')] }),
				spaceOf({ id: 's3', members: [memberOf('u1', { role: 'read' })] }),
				spaceOf({ id: 's4', members: [memberOf('u2')] })
			],
			space: true,
			prefix: 'mail-rule',
			onremovespace: () => {}
		});
		const offered = await optionsOf(screen.getByLabelText(m.rule_action_set_space()));
		expect(offered.map((option) => option.value)).toEqual(['', 's2']);
	});
});
