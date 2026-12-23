import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { confirmHint, openFiling } from '#lib/filing.ts';
import type { Space } from '#lib/masterdata.svelte.ts';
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
		['is no member there', 's-erika', false, m.filing_hint_hand_over, true],
		['is a member there', 's-max', false, m.filing_hint_hand_over_seen, false],
		['is a reader there', 's-anna', false, m.filing_hint_hand_over_seen, false],
		['is an admin', 's-erika', true, m.filing_hint_hand_over_seen, false]
	] as const)(
		'says the caller loses sight of it only where they do: the caller %s',
		(_, target, admin, hint, gone) => {
			const viewer = { id: ME, admin };
			const name = target.slice(2);
			const check = { field: 'space', suggestion: target } as unknown as Check;
			const [{ consequence }] = openFiling(check, 's-house', lookup, viewer, []).options;
			expect(consequence.includes(m.filing_hand_over_gone())).toBe(gone);
			expect(consequence).toContain(m.filing_hand_over_new({ name }));
			expect(confirmHint(target, 's-house', lookup, viewer)).toEqual({
				text: hint({ name }),
				tone: 'warning'
			});
		}
	);

	describe('says who finds it as new, who sees it anew and who no longer does', () => {
		const said = (target: string, spaces: typeof lookup.spaces) => {
			const check = { field: 'space', suggestion: target } as unknown as Check;
			const viewer = { id: ME, admin: false };
			return openFiling(check, 's-house', { ...lookup, spaces }, viewer, []).options[0].consequence;
		};
		const house = (...members: ReturnType<typeof member>[]) => ({
			...lookup.spaces.find((space) => space.id === 's-house')!,
			members: [member(ME), ...members]
		});
		const archive = {
			...lookup.spaces.find((space) => space.id === 's-team')!,
			id: 's-archive',
			name: 'Archiv'
		};
		const max = (...others: ReturnType<typeof member>[]) =>
			({ ...lookup.spaces[1], members: [member('u-max'), member(ME), ...others] }) as Space;

		it('new for the user it goes to, unless they edit where it lies', () => {
			const found = m.filing_hand_over_new({ name: 'max' });
			expect(said('s-max', [house(), max()])).toBe(found);
			expect(said('s-max', [house(member('u-max', 'read')), max()])).toBe(found);
			expect(said('s-max', [house(member('u-max')), max()])).toBe(m.filing_same_readers());
			expect(said('s-erika', [house(member('u-erika'))])).toBe(m.filing_hand_over_gone());
			// A space the caller does not see: whom it belongs to is named once.
			expect(said('s-erika', [house()])).toBe(
				`${m.filing_hand_over_gone()} ${m.filing_hand_over_new({ name: 'erika' })}`
			);
		});

		it('new for who only reads where it lies and edits where it goes', () => {
			const anna = [house(member('u-max'), member('u-anna', 'read')), max(member('u-anna'))];
			expect(said('s-max', anna)).toBe(m.filing_new_readers({ names: 'anna' }));
			const erika = [
				house(member('u-erika', 'read')),
				{ ...archive, members: [member(ME), member('u-erika')] }
			];
			expect(said('s-archive', erika)).toBe(m.filing_new_readers({ names: 'erika' }));
			// Who only reads in either sees it once it is green, wherever it lies.
			const reads = [
				house(member('u-erika', 'read')),
				{ ...archive, members: [member(ME), member('u-erika', 'read')] }
			];
			expect(said('s-archive', reads)).toBe(m.filing_same_readers());
		});

		it('nothing new for a deactivated user', () => {
			const carol = { ...max(), id: 's-carol', members: [member('u-carol'), member(ME)] } as Space;
			expect(said('s-carol', [house(), carol])).toBe(m.filing_same_readers());
		});

		it('nothing of the others where the caller does not see either space', () => {
			// An admin who loads only their own spaces.
			const check = { field: 'space', suggestion: 's-max' } as unknown as Check;
			const viewer = { id: ME, admin: true };
			const known = { ...lookup, spaces: [max(), archive] };
			expect(openFiling(check, 's-house', known, viewer, []).options[0].consequence).toBe('');
			expect(confirmHint('s-archive', 's-house', known, viewer)?.text).toBe(
				m.filing_hint_move({ space: 'Archiv' })
			);
			expect(said('s-secret', [house()])).toBe('');
		});

		it('the others of either space, but never the caller', () => {
			expect(said('s-max', [house(member('u-anna')), max(member('u-erika', 'read'))])).toBe(
				[
					m.filing_hand_over_new({ name: 'max' }),
					m.filing_new_readers({ names: 'erika' }),
					m.filing_lost_readers({ names: 'anna' })
				].join(' ')
			);
		});

		it('an admin outside the space sees it still', () => {
			const check = { field: 'space', suggestion: 's-erika' } as unknown as Check;
			const spaces = [house(), personal('erika') as Space];
			const viewer = { id: ME, admin: true };
			const [option] = openFiling(check, 's-house', { ...lookup, spaces }, viewer, []).options;
			expect(option.consequence).toBe(m.filing_hand_over_new({ name: 'erika' }));
		});
	});
});
