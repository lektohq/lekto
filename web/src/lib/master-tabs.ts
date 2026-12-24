/**
 * The master data page: its tabs as they stand in the URL (`?tab=`): contacts, document types,
 * every kind of tag, fields, the open identifiers, the proposed names.
 */
import { tabFrom, type Params } from '#lib/addresses.ts';

/** The tabs in their order; the first is the one shown without a choice. */
export const MASTER_TABS = [
	'contacts',
	'document-types',
	'tags',
	'fields',
	'identifiers',
	'proposals'
] as const;
export type MasterTab = (typeof MASTER_TABS)[number];

/** The tab a URL names; the first for none or an unknown one. */
export function masterTabOf(params: Params): MasterTab {
	return tabFrom(params, MASTER_TABS, MASTER_TABS[0]);
}
