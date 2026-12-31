// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import {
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

describe('withMade', () => {
	it('adds what was made after the options until they hold it themselves', () => {
		const options = [{ value: 'c1', label: 'Muster Bank' }];
		const made = [
			{ value: 'c2', label: 'Muster Straßenbau' },
			{ value: 'c1', label: 'Muster Bank' }
		];
		expect(withMade(options, made, (entry) => entry.value)).toEqual([options[0], made[0]]);
		expect(withMade([...options, made[0]], made, (entry) => entry.value)).toEqual([
			options[0],
			made[0]
		]);
		expect(withMade(options, [], (entry) => entry.value)).toEqual(options);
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

	it('finds every word wherever it stands, in any order', () => {
		const words = searchWords('Bäckerei  muster');
		expect(matchesWords('Muster Bäckerei', words)).toBe(true);
		expect(matchesWords('Muster Bäckerei GmbH', words)).toBe(true);
		expect(matchesWords('Muster Versicherung', words)).toBe(false);
		// A name with its aliases is one text: a word of each may be typed.
		expect(matchesAllWords('doe bäck', ['Muster Bäckerei', null, 'Jane Doe'])).toBe(true);
		expect(matchesAllWords('doe süd', ['Muster Bäckerei', 'Jane Doe'])).toBe(false);
		// No word stands over the end of one text and the start of the next.
		expect(matchesAllWords('eijane', ['Muster Bäckerei', 'Jane Doe'])).toBe(false);
		expect(matchesAllWords('  ', ['anything'])).toBe(true);
	});
});

describe('markedWords', () => {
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
		// "İ" is two letters in lower case.
		expect('İ'.toLocaleLowerCase()).toHaveLength(2);
		expect(marks('İstanbul Muster', 'stanbul')).toEqual(['stanbul']);
		expect(marks('İstanbul Muster', 'muster')).toEqual(['Muster']);
	});
});
