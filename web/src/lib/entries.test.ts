import { describe, expect, it } from 'vitest';
import { withChanged, without } from './entries.ts';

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
