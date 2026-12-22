import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { confirmHint, openFiling } from '#lib/filing.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { suggestionText } from '#lib/space-suggestion.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { signIn } from '#lib/testing/session.ts';

// The filing box and the inbox row tell a hand-over apart by the same rule as the API: another
// user's personal space, whoever is a member of it or of where the document lies.

type Check = components['schemas']['FieldCheckOut'];

const ME = 'u-john';
const member = (user_id: string, role: 'read' | 'edit' = 'edit') => ({
	user_id,
	username: user_id.slice(2),
	role,
	active: true
});
const personal = (user: string, ...others: ReturnType<typeof member>[]) => ({
	id: `s-${user}`,
	name: 'Personal',
	personal_of: `u-${user}`,
	role: 'edit' as const,
	members: [member(`u-${user}`), ...others]
});
const user = (name: string, active = true) => ({
	id: `u-${name}`,
	username: name,
	role: 'user' as const,
	personal_space_id: `s-${name}`,
	active
});

const lookup = lookupOf({
	spaces: [
		personal('john'),
		personal('max', member(ME)),
		personal('anna', member(ME, 'read')),
		{
			id: 's-house',
			name: 'Haushalt',
			personal_of: null,
			role: 'edit',
			members: [member(ME), member('u-erika', 'read')]
		},
		{ id: 's-team', name: 'Team', personal_of: null, role: 'edit', members: [member('u-erika')] }
	],
	users: [user('john'), user('erika'), user('max'), user('anna'), user('carol', false)]
});

/** Where the document lies, the suggested space, and whom it is handed over to, if anyone. */
const CASES: [string, string, string, string | null, boolean?][] = [
	['another user’s personal space', 's-john', 's-erika', 'erika'],
	['that of a user who reads where it lies', 's-house', 's-erika', 'erika'],
	['one the caller edits as a member', 's-house', 's-max', 'max'],
	['one the caller reads as a member', 's-house', 's-anna', 'anna'],
	['that of a deactivated user', 's-john', 's-carol', 'carol'],
	['the caller’s own', 's-house', 's-john', null],
	['the caller’s own, from a space they are no member of', 's-team', 's-john', null, true],
	['a shared space', 's-john', 's-house', null],
	['the space where it lies, another user’s', 's-erika', 's-erika', null, true]
];

describe('a suggested hand-over', () => {
	beforeEach(() => signIn());
	afterEach(() => session.clear());

	it.each(CASES)('%s', (_, current, target, receiver, admin = false) => {
		const viewer = { id: ME, admin };
		const check = { field: 'space', suggestion: target } as unknown as Check;
		const filing = openFiling(check, current, lookup, viewer, []);
		const box = filing.options[0];
		const row = suggestionText(target, current, lookup, viewer);
		const name = receiver ?? target.slice(2);
		const title = m.move_hand_over({ name });
		const lead = m.filing_lead_hand_over({ name });
		const suggestion = m.space_suggestion_hand_over({ name });
		if (receiver) {
			expect([box.kind, box.title, filing.lead, row]).toEqual([
				'hand_over',
				title,
				lead,
				suggestion
			]);
		} else {
			expect(box.kind).not.toBe('hand_over');
			expect(box.title).not.toBe(title);
			expect(filing.lead).not.toBe(lead);
			expect(row).not.toBe(suggestion);
		}
	});

	it.each([
		[
			'is no member there',
			's-erika',
			false,
			m.filing_hint_hand_over,
			m.filing_hand_over_consequence
		],
		['is a member there', 's-max', false, m.filing_hint_hand_over_seen, m.filing_hand_over_seen],
		['is a reader there', 's-anna', false, m.filing_hint_hand_over_seen, m.filing_hand_over_seen],
		['is an admin', 's-erika', true, m.filing_hint_hand_over_seen, m.filing_hand_over_seen]
	] as const)(
		'says the caller loses sight of it only where they do: the caller %s',
		(_, target, admin, hint, consequence) => {
			const viewer = { id: ME, admin };
			const name = target.slice(2);
			const check = { field: 'space', suggestion: target } as unknown as Check;
			expect(openFiling(check, 's-house', lookup, viewer, []).options[0].consequence).toBe(
				consequence({ name })
			);
			expect(confirmHint(target, 's-house', lookup, viewer)).toEqual({
				text: hint({ name }),
				tone: 'warning'
			});
		}
	);
});
