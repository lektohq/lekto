import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { intakeSpaceOf, userOf } from '#lib/testing/master-data.ts';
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
				intakeSpaceOf({ id: 's1', personal_of: 'u1', editors: ['u1'] }),
				intakeSpaceOf({ id: 's2', editors: ['u1', 'u2'] }),
				intakeSpaceOf({ id: 's3', editors: ['u2'] })
			],
			space: true,
			prefix: 'mail-rule',
			onremovespace: () => {}
		});
		const offered = await optionsOf(screen.getByLabelText(m.rule_action_set_space()));
		expect(offered.map((option) => option.value)).toEqual(['', 's2']);
	});

	it('keeps a space the person does not edit, named so, with what is wrong about it', async () => {
		render(RuleTakerRows, {
			userId: 'u1',
			spaceId: 's3',
			users: USERS,
			spaces: [intakeSpaceOf({ id: 's2', editors: ['u1'] }), intakeSpaceOf({ id: 's3' })],
			space: true,
			errors: { space: 'not your space' },
			prefix: 'mail-rule',
			onremovespace: () => {}
		});
		const place = screen.getByLabelText(m.rule_action_set_space());
		expect((await optionsOf(place)).at(-1)).toEqual({
			value: 's3',
			label: m.rule_space_unreachable()
		});
		expect(place.closest('[data-rule-row]')!.textContent).toContain('not your space');
	});
});
