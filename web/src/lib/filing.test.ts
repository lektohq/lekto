import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import {
	confirmHint,
	filingKind,
	initialChoice,
	memberChips,
	openFiling,
	readersLaterText,
	visibleText,
	whereText
} from '#lib/filing.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { openSpaceCheck } from '#lib/space-suggestion.ts';
import { lookupOf } from '#lib/testing/master-data.ts';

type Check = components['schemas']['FieldCheckOut'];
type Member = components['schemas']['SpaceOut']['members'][number];

const JOHN = 'u-john';
const ERIKA = 'u-erika';
const MINE = 's-mine';
const ERIKAS = 's-erika';
const HOME = 's-home';

const lookup = lookupOf({
	spaces: [
		{
			id: MINE,
			name: 'Personal',
			personal_of: JOHN,
			role: 'edit',
			members: [{ user_id: JOHN, role: 'edit', username: 'john', active: true }]
		},
		{
			id: HOME,
			name: 'Haushalt',
			personal_of: null,
			role: 'edit',
			members: [
				{ user_id: JOHN, role: 'edit', username: 'john', active: true },
				{ user_id: ERIKA, role: 'read', username: 'erika', display_name: 'Jane Doe', active: true }
			]
		}
	],
	users: [
		{ id: JOHN, username: 'john', role: 'user', personal_space_id: MINE },
		{
			id: ERIKA,
			username: 'erika',
			display_name: 'Jane Doe',
			role: 'user',
			personal_space_id: ERIKAS
		}
	]
});

const john = { id: JOHN, admin: false };
const choices = [{ value: HOME }, { value: ERIKAS }];

function spaceCheck(fields: Partial<Check>): Check {
	return {
		field: 'space',
		outcome: 'uncertain',
		confidence: 0.89,
		reason: null,
		proposed: null,
		evidence: null,
		value: null,
		suggestion: null,
		new_name: null,
		...fields
	} as Check;
}

describe('filing', () => {
	it('finds the open space check among the open nodes', () => {
		const check = spaceCheck({});
		expect(
			openSpaceCheck([{ node: 'judge', outcome: 'uncertain', reason: null, fields: [check] }])
		).toBe(check);
		expect(openSpaceCheck([])).toBeNull();
		// Of two the one with a suggestion, else the first.
		const [suggesting, without] = [spaceCheck({ suggestion: HOME }), spaceCheck({})];
		const nodes = (...checks: Check[]) =>
			checks.map((each) => ({
				node: 'judge' as const,
				outcome: 'uncertain' as const,
				reason: null,
				fields: [each]
			}));
		expect(openSpaceCheck(nodes(check, suggesting))).toBe(suggesting);
		expect(openSpaceCheck(nodes(check, without))).toBe(check);
	});

	it('tells staying, moving and handing over apart', () => {
		expect(filingKind(MINE, MINE, lookup, john)).toBe('stay');
		expect(filingKind(HOME, MINE, lookup, john)).toBe('move');
		expect(filingKind(ERIKAS, MINE, lookup, john)).toBe('hand_over');
	});

	it('offers the suggestion first, the other spaces named, and staying, each once', () => {
		const filing = openFiling(
			spaceCheck({
				suggestion: ERIKAS,
				candidates: [
					{
						value: MINE,
						label: '',
						contradicted: true,
						sources: [{ signal: 'signal_neighbours', names: true, votes: 5, found: 5 }]
					},
					{
						value: ERIKAS,
						label: '',
						contradicted: true,
						sources: [{ signal: 'signal_llm', names: true, recipient: true }]
					}
				] as Check['candidates']
			}),
			MINE,
			lookup,
			john,
			choices
		);
		expect(filing.options.map((option) => [option.value, option.kind])).toEqual([
			[ERIKAS, 'hand_over'],
			[MINE, 'stay']
		]);
		expect(filing.lead).toBe(m.filing_lead_hand_over({ name: 'Jane Doe' }));
		expect(filing.options[0].chips.map((chip) => chip.text)).toEqual([
			m.filing_chip_recipient({ name: 'Jane Doe' }),
			m.filing_chip_model()
		]);
		expect(filing.options[1].title).toBe(m.filing_stay({ space: m.space_personal() }));
		expect(initialChoice(filing)).toBe(ERIKAS);
	});

	it('chooses nothing when the signals disagree or the suggestion is not the caller’s to take', () => {
		const disagreeing = openFiling(
			spaceCheck({
				candidates: [
					{ value: HOME, label: '', contradicted: true, sources: [] },
					{ value: MINE, label: '', contradicted: true, sources: [] }
				] as Check['candidates']
			}),
			MINE,
			lookup,
			john,
			choices
		);
		expect(disagreeing.disagree).toBe(true);
		expect(initialChoice(disagreeing)).toBe('');
		const unavailable = openFiling(spaceCheck({ suggestion: HOME }), MINE, lookup, john, []);
		expect(unavailable.options[0].choosable).toBe(false);
		expect(initialChoice(unavailable)).toBe('');
	});

	it('says what each choice does above "Confirm"', () => {
		expect(confirmHint('', MINE, lookup, john)).toEqual({
			text: m.filing_choose_first(),
			tone: 'hint'
		});
		expect(confirmHint(MINE, MINE, lookup, john)).toBeNull();
		expect(confirmHint(ERIKAS, MINE, lookup, john)).toEqual({
			text: m.filing_hint_hand_over({ name: 'Jane Doe' }),
			tone: 'warning'
		});
		expect(confirmHint(ERIKAS, MINE, lookup, { id: JOHN, admin: true })?.text).toBe(
			m.filing_hint_hand_over_seen({ name: 'Jane Doe' })
		);
		expect(confirmHint(HOME, MINE, lookup, john)).toEqual({
			text: m.filing_hint_move_readers({ space: 'Haushalt', names: 'Jane Doe' }),
			tone: 'hint'
		});
	});

	it('reads another person’s space as theirs', () => {
		const admin = { id: 'u-admin', admin: true };
		const filing = openFiling(spaceCheck({}), MINE, lookup, admin, []);
		expect(filing.options[0].title).toBe(m.filing_stay_with({ name: 'john' }));
		expect(whereText(MINE, lookup, admin, true)).toBe(
			m.filing_where_person({ name: 'john', visible: m.visible_to({ names: 'john' }) })
		);
		expect(confirmHint(ERIKAS, HOME, lookup, { id: JOHN, admin: false })?.tone).toBe('warning');
	});

	it('lists the members, the caller first, readers once the document is green', () => {
		const home = lookup.spaces[1].members;
		expect(memberChips(home, john, true)).toEqual([
			{ key: JOHN, text: m.filing_you_edit() },
			{ key: ERIKA, text: m.filing_member_read({ name: 'Jane Doe' }) }
		]);
		expect(memberChips(home, john, false)).toEqual([
			{ key: JOHN, text: m.filing_you_edit() },
			{ key: ERIKA, text: m.filing_member_read_later({ name: 'Jane Doe' }) }
		]);
		expect(whereText(MINE, lookup, john, true)).toBe(
			m.filing_where({ space: m.space_personal(), visible: m.visible_to_you() })
		);
	});

	it('leaves a deactivated member out of the chips', () => {
		const members = [
			{ user_id: JOHN, role: 'edit', username: 'john', active: true },
			{ user_id: 'u-alice', role: 'edit', username: 'alice', active: true },
			{ user_id: 'u-carol', role: 'edit', username: 'carol', active: false }
		] as unknown as Member[];
		expect(memberChips(members, john, true).map((chip) => chip.key)).toEqual([JOHN, 'u-alice']);
	});

	it('keeps two members of one display name apart', () => {
		const twins = [
			{ user_id: JOHN, role: 'edit', username: 'john', active: true },
			{ user_id: 'u-erika-1', role: 'read', username: 'erika1', display_name: 'Erika' },
			{ user_id: 'u-erika-2', role: 'read', username: 'erika2', display_name: 'Erika' }
		] as unknown as Member[];
		const chips = memberChips(twins, john, true);
		expect(chips.map((chip) => chip.text)).toEqual([
			m.filing_you_edit(),
			m.filing_member_read({ name: 'Erika' }),
			m.filing_member_read({ name: 'Erika' })
		]);
		expect(new Set(chips.map((chip) => chip.key)).size).toBe(3);
	});

	it('lists the people who see it as the language lists', () => {
		const three = [
			{ user_id: JOHN, role: 'edit', username: 'john', display_name: 'John Doe' },
			{ user_id: 'u-jane', role: 'read', username: 'jane', display_name: 'Jane Doe' },
			{ user_id: 'u-erika', role: 'read', username: 'erika', display_name: 'Erika Mustermann' },
			{ user_id: 'u-max', role: 'read', username: 'max', display_name: 'Mustermann' }
		] as unknown as Member[];
		expect(visibleText(three, john, true)).toBe(
			m.visible_to({ names: formatList(['Jane Doe', 'Erika Mustermann', 'Mustermann']) })
		);
		expect(formatList(['Jane Doe', 'Erika Mustermann', 'Mustermann'])).not.toBe(
			'Jane Doe, Erika Mustermann, Mustermann'
		);
	});

	it('names no deactivated member as seeing the document, now or later', () => {
		const sleeping = [
			{ user_id: JOHN, role: 'edit', username: 'john', active: true },
			{ user_id: 'u-jane', role: 'edit', username: 'jane', display_name: 'Jane Doe', active: true },
			{ user_id: 'u-carol', role: 'edit', username: 'carol', display_name: 'Carol', active: false },
			{ user_id: 'u-dave', role: 'read', username: 'dave', display_name: 'Dave', active: false }
		] as unknown as Member[];
		expect(visibleText(sleeping, john, false)).toBe(m.visible_to({ names: 'Jane Doe' }));
		expect(visibleText(sleeping, john, true)).toBe(m.visible_to({ names: 'Jane Doe' }));
		expect(readersLaterText(sleeping, john, false)).toBeNull();
		// Nobody active else: visible to you only.
		expect(visibleText(sleeping.slice(2), john, true)).toBe(m.visible_to_you());
	});

	it('names no deactivated member as newly or no longer seeing it in a move', () => {
		const gone = { ...lookup.spaces[1].members[1], active: false };
		const sleeping = lookupOf({
			spaces: [
				{
					...lookup.spaces[0],
					members: [lookup.spaces[0].members[0], { ...gone, user_id: 'u-old' }]
				},
				{ ...lookup.spaces[1], members: [lookup.spaces[1].members[0], gone] }
			],
			users: lookup.users
		});
		expect(confirmHint(HOME, MINE, sleeping, john)?.text).toBe(
			m.filing_hint_move({ space: 'Haushalt' })
		);
	});

	it('says who sees the document now and who once it is green', () => {
		const home = lookup.spaces[1].members;
		expect(visibleText(home, john, true)).toBe(m.visible_to({ names: 'Jane Doe' }));
		expect(visibleText(home, john, false)).toBe(m.visible_to_you());
		expect(readersLaterText(home, john, false)).toBe(
			m.visible_to_readers_later({ names: 'Jane Doe' })
		);
		expect(readersLaterText(home, john, true)).toBeNull();
	});
});
