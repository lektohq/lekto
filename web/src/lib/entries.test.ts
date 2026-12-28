import { describe, expect, it } from 'vitest';
import { carried, withChanged, without } from './entries.ts';

const LIST = [
	{ id: 'a', name: 'A' },
	{ id: 'b', name: 'B' },
	{ id: 'c', name: 'C' }
];

describe('the entries of a list', () => {
	it('puts a changed one in its place, and adds none the list does not have', () => {
		expect(withChanged(LIST, { id: 'b', name: 'New' }).map((entry) => entry.name)).toEqual([
			'A',
			'New',
			'C'
		]);
		expect(withChanged(LIST, { id: 'd', name: 'D' })).toEqual(LIST);
	});

	it('takes out the one that is gone', () => {
		expect(without(LIST, 'b').map((entry) => entry.id)).toEqual(['a', 'c']);
		expect(without(LIST, 'd')).toEqual(LIST);
	});
});

describe('a set two people change at once', () => {
	it('has what one put in, not what they took out, and the rest as the other left it', () => {
		// One takes "b" out and puts "c" in; the other took "a" out and put "d" in.
		expect(carried(['a', 'b'], ['a', 'c'], ['b', 'd'])).toEqual(['d', 'c']);
	});

	it('is what one made of it where nobody else changed it', () => {
		expect(carried(['a', 'b'], ['c', 'a'], ['a', 'b'])).toEqual(['a', 'c']);
	});

	it('has what both put in once', () => {
		expect(carried([], ['a'], ['a'])).toEqual(['a']);
	});
});
