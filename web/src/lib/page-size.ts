/**
 * How many rows a table shows per page (`Pagination`), chosen from a few sizes and remembered
 * per table in this browser: wherever that table shows, the same choice
 * holds. Without storage the default holds.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */

/** The tables that offer a choice of page size. */
export type PagedTable =
	| 'jobs'
	| 'deliveries'
	| 'documents'
	| 'mails'
	| 'files'
	| 'contacts'
	| 'document-types'
	| 'fields';

/** The sizes a table offers, at most 100. */
export const PAGE_SIZES: Record<PagedTable, readonly number[]> = {
	jobs: [25, 50, 100],
	deliveries: [25, 50, 100],
	documents: [25, 50, 100],
	mails: [25, 50, 100],
	files: [25, 50, 100],
	contacts: [25, 50, 100],
	'document-types': [25, 50, 100],
	fields: [25, 50, 100]
};

/** The size of a table until one is chosen: the jobs and the deliveries 25, the documents 50,
 * the mails of a mailbox and the files of a folder 25 as the deliveries, the lists of the
 * master data 25. */
export const DEFAULT_PAGE_SIZES: Record<PagedTable, number> = {
	jobs: 25,
	deliveries: 25,
	documents: 50,
	mails: 25,
	files: 25,
	contacts: 25,
	'document-types': 25,
	fields: 25
};

function key(table: PagedTable): string {
	return `lekto.page-size.${table}`;
}

/** The size this browser last chose for `table`, else the default. */
export function rememberedPageSize(table: PagedTable): number {
	let found: string | null = null;
	try {
		found = globalThis.localStorage?.getItem(key(table)) ?? null;
	} catch {
		// Not readable: the default holds.
	}
	const size = Number(found);
	return PAGE_SIZES[table].includes(size) ? size : DEFAULT_PAGE_SIZES[table];
}

/** Remember `size` for `table`; the default is forgotten rather than stored. */
export function rememberPageSize(table: PagedTable, size: number): void {
	try {
		if (size === DEFAULT_PAGE_SIZES[table]) globalThis.localStorage?.removeItem(key(table));
		else globalThis.localStorage?.setItem(key(table), String(size));
	} catch {
		// Not remembered: the default holds next time.
	}
}
