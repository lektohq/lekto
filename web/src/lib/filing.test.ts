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
import { openCheck, openNode, candidateOf, sourceOf } from '#lib/testing/documents.ts';
import {
	lookupOf,
	householdOf,
	JOHN,
	HOME,
	ERIKAS,
	JOHNS,
	ERIKA,
	memberOf
} from '#lib/testing/master-data.ts';

type Check = components['schemas']['FieldCheckOut'];

const lookup = householdOf();

const john = { id: JOHN, admin: false };
const choices = [{ value: HOME }, { value: ERIKAS }];

const spaceCheck = (changes: Partial<Check> = {}) => openCheck('space', null, changes);

describe('filing', () => {
	it('finds the open space check among the open nodes', () => {
		const check = spaceCheck();
		expect(openSpaceCheck([openNode('judge', null, [check])])).toBe(check);
		expect(openSpaceCheck([])).toBeNull();
		// Of two the one with a suggestion, else the first.
		const [suggesting, without] = [spaceCheck({ suggestion: HOME }), spaceCheck()];
		const nodes = (...checks: Check[]) => checks.map((each) => openNode('judge', null, [each]));
		expect(openSpaceCheck(nodes(check, suggesting))).toBe(suggesting);
		expect(openSpaceCheck(nodes(check, without))).toBe(check);
	});

	it('tells staying, moving and handing over apart', () => {
		expect(filingKind(JOHNS, JOHNS, lookup, john)).toBe('stay');
		expect(filingKind(HOME, JOHNS, lookup, john)).toBe('move');
		expect(filingKind(ERIKAS, JOHNS, lookup, john)).toBe('hand_over');
	});

	it('offers the suggestion first, the other spaces named, and staying, each once', () => {
		const filing = openFiling(
			spaceCheck({
				suggestion: ERIKAS,
				candidates: [
					candidateOf(JOHNS, '', [sourceOf('signal_neighbours', { votes: 5, found: 5 })], {
						contradicted: true
					}),
					candidateOf(ERIKAS, '', [sourceOf('signal_llm', { recipient: true, names: false })], {
						contradicted: true
					})
				]
			}),
			JOHNS,
			lookup,
			john,
			choices
		);
		expect(filing.options.map((option) => [option.value, option.kind])).toEqual([
			[ERIKAS, 'hand_over'],
			[JOHNS, 'stay']
		]);
		// Staying is no space among `choices`, and may be chosen all the same.
		expect(filing.options.map((option) => option.choosable)).toEqual([true, true]);
		expect(filing.lead).toBe(m.filing_lead_hand_over({ name: 'Jane Doe' }));
		expect(filing.options[0].chips.map((chip) => [chip.text, chip.strong])).toEqual([
			[m.filing_chip_recipient({ name: 'Jane Doe' }), true]
		]);
		expect(filing.options[1].title).toBe(m.filing_stay({ space: m.space_personal() }));
		expect(initialChoice(filing)).toBe(ERIKAS);
	});

	it('chooses nothing when the signals disagree or the suggestion is not the caller’s to take', () => {
		const disagreeing = openFiling(
			spaceCheck({
				candidates: [
					candidateOf(HOME, '', [], { contradicted: true }),
					candidateOf(JOHNS, '', [], { contradicted: true })
				]
			}),
			JOHNS,
			lookup,
			john,
			choices
		);
		expect(disagreeing.disagree).toBe(true);
		expect(initialChoice(disagreeing)).toBe('');
		const unavailable = openFiling(spaceCheck({ suggestion: HOME }), JOHNS, lookup, john, []);
		expect(unavailable.options[0].choosable).toBe(false);
		expect(initialChoice(unavailable)).toBe('');
	});

	it('asks to choose where one space alone is named: no signal disagrees', () => {
		const filing = openFiling(
			spaceCheck({ candidates: [candidateOf(HOME, 'Haushalt')] }),
			JOHNS,
			lookup,
			john,
			choices
		);
		expect(filing).toMatchObject({
			disagree: false,
			status: m.filing_status_open(),
			lead: m.filing_lead_choose()
		});
	});

	it('says what each choice does above "Confirm"', () => {
		expect(confirmHint('', JOHNS, lookup, john)).toEqual({
			text: m.filing_choose_first(),
			tone: 'hint'
		});
		expect(confirmHint(JOHNS, JOHNS, lookup, john)).toBeNull();
		expect(confirmHint(ERIKAS, JOHNS, lookup, john)).toEqual({
			text: m.filing_hint_hand_over({ name: 'Jane Doe' }),
			tone: 'warning'
		});
		expect(confirmHint(ERIKAS, JOHNS, lookup, { id: JOHN, admin: true })?.text).toBe(
			m.filing_hint_hand_over_seen({ name: 'Jane Doe' })
		);
		expect(confirmHint(HOME, JOHNS, lookup, john)).toEqual({
			text: m.filing_hint_move_readers({ space: 'Haushalt', names: 'Jane Doe' }),
			tone: 'hint'
		});
	});

	it('reads another person’s space as theirs', () => {
		const admin = { id: 'u-admin', admin: true };
		const filing = openFiling(spaceCheck(), JOHNS, lookup, admin, []);
		expect(filing.options[0].title).toBe(m.filing_stay_with({ name: 'john' }));
		expect(whereText(JOHNS, lookup, admin, true)).toBe(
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
		expect(whereText(JOHNS, lookup, john, true)).toBe(
			m.filing_where({ space: m.space_personal(), visible: m.visible_to_you() })
		);
	});

	it('leaves a deactivated member out of the chips', () => {
		const members = [
			memberOf(JOHN, { username: 'john' }),
			memberOf('u-alice', { username: 'alice' }),
			memberOf('u-carol', { username: 'carol', active: false })
		];
		expect(memberChips(members, john, true).map((chip) => chip.key)).toEqual([JOHN, 'u-alice']);
	});

	it('keeps two members of one display name apart', () => {
		const twins = [
			memberOf(JOHN, { username: 'john' }),
			memberOf('u-erika-1', { username: 'erika1', display_name: 'Erika', role: 'read' }),
			memberOf('u-erika-2', { username: 'erika2', display_name: 'Erika', role: 'read' })
		];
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
			memberOf(JOHN, { username: 'john', display_name: 'John Doe' }),
			memberOf('u-jane', { username: 'jane', display_name: 'Jane Doe', role: 'read' }),
			memberOf('u-erika', { username: 'erika', display_name: 'Erika Mustermann', role: 'read' }),
			memberOf('u-max', { username: 'max', display_name: 'Mustermann', role: 'read' })
		];
		expect(visibleText(three, john, true)).toBe(
			m.visible_to({ names: formatList(['Jane Doe', 'Erika Mustermann', 'Mustermann']) })
		);
		expect(formatList(['Jane Doe', 'Erika Mustermann', 'Mustermann'])).not.toBe(
			'Jane Doe, Erika Mustermann, Mustermann'
		);
	});

	it('names no deactivated member as seeing the document, now or later', () => {
		const sleeping = [
			memberOf(JOHN, { username: 'john' }),
			memberOf('u-jane', { username: 'jane', display_name: 'Jane Doe' }),
			memberOf('u-carol', { username: 'carol', display_name: 'Carol', active: false }),
			memberOf('u-dave', { username: 'dave', display_name: 'Dave', role: 'read', active: false })
		];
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
		expect(confirmHint(HOME, JOHNS, sleeping, john)?.text).toBe(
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
