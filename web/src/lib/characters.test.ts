import { describe, expect, it } from 'vitest';
import { characters, shortened, tooLong } from './characters.ts';

describe('the characters of a text', () => {
	it('are those the API counts: an emoji is one', () => {
		expect(characters('a🧾b')).toEqual(['a', '🧾', 'b']);
		expect([tooLong('🧾🧾', 2), tooLong('🧾🧾🧾', 2)]).toEqual([false, true]);
	});

	it('stand in full up to the most there is room for, then with an ellipsis', () => {
		expect(shortened('Strom', 5)).toBe('Strom');
		expect(shortened('Stromrechnung', 5)).toBe('Stro…');
	});

	it('are cut between two emoji, never within one', () => {
		expect(shortened('🧾🧾🧾', 3)).toBe('🧾🧾🧾');
		expect(shortened('🧾🧾🧾🧾', 3)).toBe('🧾🧾…');
	});
});
