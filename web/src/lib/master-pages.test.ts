import { describe, expect, it } from 'vitest';
import { masterSortOf, masterSortShort, rememberMasterSort, sortItems } from './master-pages.ts';

describe('the sort of a master data list', () => {
	it('is by name until one is chosen; the link wins over the one remembered', () => {
		const none = new URLSearchParams();
		expect(masterSortOf(none, 'contacts')).toBe('name');
		rememberMasterSort('contacts', 'documents');
		expect(masterSortOf(none, 'contacts')).toBe('documents');
		expect(masterSortOf(none, 'document-types')).toBe('name');
		expect(masterSortOf(new URLSearchParams('sort=name'), 'contacts')).toBe('name');
		expect(masterSortOf(new URLSearchParams('sort=nonsense'), 'contacts')).toBe('documents');
	});

	it('forgets "by name" rather than storing it', () => {
		rememberMasterSort('document-types', 'documents');
		rememberMasterSort('document-types', 'name');
		expect(localStorage.getItem('lekto.master-sort.document-types')).toBeNull();
	});

	it('keeps the API’s order by name, or puts the most documents first and keeps it for ties', () => {
		const items = [
			{ id: 'a', document_count: 2 },
			{ id: 'b', document_count: 9 },
			{ id: 'c', document_count: null },
			{ id: 'd', document_count: 9 }
		];
		expect(sortItems(items, 'name').map((item) => item.id)).toEqual(['a', 'b', 'c', 'd']);
		expect(sortItems(items, 'documents').map((item) => item.id)).toEqual(['b', 'd', 'a', 'c']);
	});

	it('goes up by name, and down from the most documents', () => {
		expect(masterSortShort('name').direction).toBe('up');
		expect(masterSortShort('documents').direction).toBe('down');
	});
});
