import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	childCounts,
	kindFilter,
	rememberCollapsed,
	rememberedCollapsed,
	searched
} from './tag-kinds.ts';
import { withoutStorage } from '#lib/testing/browser.ts';
import { tagAt } from '#lib/testing/master-data.ts';

const TAGS = [
	tagAt('a', ['Tax'], null),
	tagAt('b', ['Tax', 'Tax 2025'], 'a'),
	tagAt('c', ['Tax', 'Tax 2025', 'Receipts'], 'b'),
	tagAt('d', ['Health'], null)
];

afterEach(() => {
	localStorage.clear();
	vi.restoreAllMocks();
});

describe('the Tags tab', () => {
	it('reads the kind from the URL, all kinds for none or an unknown one', () => {
		expect(kindFilter(new URLSearchParams('tab=tags&kind=topics'))).toBe('topics');
		expect(kindFilter(new URLSearchParams('tab=tags&kind=persons'))).toBeNull();
		expect(kindFilter(new URLSearchParams('tab=tags'))).toBeNull();
	});

	it('remembers collapsed sections, and forgets garbage or missing storage', () => {
		rememberCollapsed(['topics', 'tags']);
		expect(rememberedCollapsed()).toEqual(['tags', 'topics']);
		localStorage.setItem('lekto.master-data.tags.collapsed', '{"no": 1');
		expect(rememberedCollapsed()).toEqual([]);
		withoutStorage(() => expect(rememberedCollapsed()).toEqual([]));
	});

	it('searches the paths and keeps the tags above a match', () => {
		expect(searched(TAGS, 'receipts').map((found) => found.id)).toEqual(['a', 'b', 'c']);
		expect(searched(TAGS, 'tax').map((found) => found.id)).toEqual(['a', 'b', 'c']);
		expect(searched(TAGS, 'health').map((found) => found.id)).toEqual(['d']);
		expect(searched(TAGS, '  ')).toHaveLength(4);
	});

	it('counts the tags right below each', () => {
		expect([...childCounts(TAGS)]).toEqual([
			['a', 1],
			['b', 1]
		]);
	});
});
