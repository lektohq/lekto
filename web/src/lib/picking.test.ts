import { describe, expect, it } from 'vitest';
import {
	byLetter,
	flipped,
	markedWords,
	matchesAllWords,
	matchesWords,
	searchWords,
	toggled,
	withMade
} from './picking.ts';

describe('toggled', () => {
	it('adds a value once and removes every copy of it', () => {
		expect(toggled(['a'], 'b', true)).toEqual(['a', 'b']);
		expect(toggled(['a', 'b', 'b'], 'b', false)).toEqual(['a']);
	});

	it('leaves the given list as it was', () => {
		const selected = ['a'];
		toggled(selected, 'b', true);
		expect(selected).toEqual(['a']);
	});
});

describe('flipped', () => {
	it('takes a value out when it is in, else adds it', () => {
		expect(flipped(['a', 'b'], 'a')).toEqual(['b']);
		expect(flipped(['b'], 'a')).toEqual(['b', 'a']);
	});
});

describe('withMade', () => {
	it('adds what was made after the options until they hold it themselves', () => {
		const options = [{ value: 'c1', label: 'Muster Bank' }];
		const made = [
			{ value: 'c2', label: 'Muster Straßenbau' },
			{ value: 'c1', label: 'Muster Bank' }
		];
		expect(withMade(options, made)).toEqual([options[0], made[0]]);
		expect(withMade([...options, made[0]], made)).toEqual([options[0], made[0]]);
		expect(withMade(options, [])).toEqual(options);
	});
});

describe('searchWords and matchesWords', () => {
	it('match regardless of case and surrounding space', () => {
		const words = searchWords('  Nord ');
		expect(matchesWords('Nord Muster Versicherung', words)).toBe(true);
		expect(matchesWords('nordsee', words)).toBe(true);
		expect(matchesWords('Süd', words)).toBe(false);
	});

	it('match everything without words', () => {
		expect(searchWords('   ')).toBe('');
		expect(matchesWords('anything', '')).toBe(true);
	});

	it('finds every word wherever it stands, in any order (WH-04)', () => {
		// The pickers held the query as one piece: "Bäckerei Muster" did not find "Muster
		// Bäckerei", and an admin was offered to create the contact a second time.
		const words = searchWords('Bäckerei  muster');
		expect(matchesWords('Muster Bäckerei', words)).toBe(true);
		expect(matchesWords('Muster Bäckerei GmbH', words)).toBe(true);
		expect(matchesWords('Muster Versicherung', words)).toBe(false);
		// A name with its aliases is one text: a word of each may be typed.
		expect(matchesAllWords('doe bäck', ['Muster Bäckerei', null, 'Jane Doe'])).toBe(true);
		expect(matchesAllWords('doe süd', ['Muster Bäckerei', 'Jane Doe'])).toBe(false);
		expect(matchesAllWords('  ', ['anything'])).toBe(true);
	});
});

describe('markedWords (WF-06)', () => {
	const marks = (text: string, query: string) =>
		markedWords(text, searchWords(query))
			.filter((part) => part.marked)
			.map((part) => part.text);

	it('marks each word where it stands, as it is written', () => {
		expect(marks('Muster Bäckerei', 'bäckerei muster')).toEqual(['Muster', 'Bäckerei']);
		expect(markedWords('Muster Bank', 'bank')).toEqual([
			{ text: 'Muster ', marked: false },
			{ text: 'Bank', marked: true }
		]);
		// Two words that meet are one mark.
		expect(marks('Nordsee', 'nord see')).toEqual(['Nordsee']);
		expect(markedWords('Süd', '')).toEqual([{ text: 'Süd', marked: false }]);
	});

	it('moves no mark for a letter whose lower case is longer', () => {
		// "İ" is two letters in lower case: a mark taken from the lower case slid one along.
		expect('İ'.toLocaleLowerCase()).toHaveLength(2);
		expect(marks('İstanbul Muster', 'stanbul')).toEqual(['stanbul']);
		expect(marks('İstanbul Muster', 'muster')).toEqual(['Muster']);
	});
});

describe('byLetter', () => {
	const named = (...labels: string[]) => labels.map((label) => ({ label }));
	const letters = (labels: string[], locale: string) =>
		byLetter(named(...labels), locale).map(
			(group) => `${group.letter}: ${group.items.map((item) => item.label).join(', ')}`
		);

	it('files an umlaut under its plain letter in German: no letter comes twice', () => {
		expect(
			letters(['Auto Muster', 'Zoo Muster', 'Ärztekammer Muster', 'Apotheke Muster'], 'de-DE')
		).toEqual(['A: Apotheke Muster, Ärztekammer Muster, Auto Muster', 'Z: Zoo Muster']);
		// Also when the umlaut comes first in its group.
		expect(letters(['Öl Muster', 'Ost Muster', 'Übung', 'Uhr'], 'de-DE')).toEqual([
			'O: Öl Muster, Ost Muster',
			'U: Übung, Uhr'
		]);
	});

	it('keeps a letter of its own where the language has one', () => {
		// Swedish sorts Ä after Z, as a letter apart.
		expect(letters(['Ärende', 'Avtal', 'Zon'], 'sv-SE')).toEqual([
			'A: Avtal',
			'Z: Zon',
			'Ä: Ärende'
		]);
	});

	it('takes small and capital letters as one, and names the group by the capital', () => {
		expect(letters(['bank muster', 'Bäckerei Muster', 'amt'], 'de-DE')).toEqual([
			'A: amt',
			'B: Bäckerei Muster, bank muster'
		]);
	});

	it('groups digits and names without a letter each by their first sign', () => {
		expect(letters(['24/7 Muster', '2 Muster', ' Muster ', ''], 'de-DE')).toEqual([
			': ',
			'2: 2 Muster, 24/7 Muster',
			'M:  Muster '
		]);
	});

	it('leaves the given list as it was', () => {
		const items = named('B', 'A');
		byLetter(items, 'de-DE');
		expect(items.map((item) => item.label)).toEqual(['B', 'A']);
	});
});
