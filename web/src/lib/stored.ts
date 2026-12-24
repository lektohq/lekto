/**
 * What this browser remembers for the web UI. Without storage (a private window, blocked site
 * data) nothing is found and nothing kept, and the defaults hold. Every key stands here, so that
 * what is to go when someone signs out is seen at once (`forgetFilters`).
 */
export const STORED = {
	sortList: 'lekto.documents.sort.list',
	sortSearch: 'lekto.documents.sort.search',
	layout: 'lekto.documents.layout',
	filters: 'lekto.documents.filters',
	filtersCollapsed: 'lekto.documents.filters-collapsed',
	allUsers: 'lekto.scope.all-users',
	tagsCollapsed: 'lekto.master-data.tags.collapsed',
	/** The sort of a master data list. */
	masterSort: (list: string) => `lekto.master-sort.${list}`,
	/** The page size of a table. */
	pageSize: (table: string) => `lekto.page-size.${table}`
} as const;

export function stored(key: string): string | null {
	try {
		return globalThis.localStorage?.getItem(key) ?? null;
	} catch {
		return null;
	}
}

/** Remember `value`; null forgets it. */
export function store(key: string, value: string | null): void {
	try {
		if (value === null) globalThis.localStorage?.removeItem(key);
		else globalThis.localStorage?.setItem(key, value);
	} catch {
		// Holds for this page only.
	}
}
