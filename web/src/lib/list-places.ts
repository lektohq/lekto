/**
 * The documents of the list a document was opened from, in its order (web/DESIGN.md,
 * "Navigation between list and detail"): its filters, sort and the documents a link selected
 * come from the list's URL, its words from the way back (`return-to.svelte.ts`). The document
 * view shows where the document stands among them, with the ones before and after it, as it
 * does for the inbox.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import { apiQuery, parseFilters } from '#lib/filters.ts';
import { sortFieldOf, sortOf, type FieldSort, type ListSort, type Sort } from '#lib/listing.ts';
import { selectionOf } from '#lib/selection.ts';
import type { Order } from '#lib/step-places.svelte.ts';

/** A search is read in pages of the most `POST /documents/search` takes. */
export const SEARCH_PAGE_MAX = 100;
/** How far previous/next looks into the hits of a search, fewer than into a list; a hit further
 * back is opened from the list. */
export const SEARCH_PLACES_MAX = 200;

/** The documents of the list at `url` (its path and query), searched for `words`, in its order;
 * `wordsOnly`: by the words alone, as the list searched while the meaning was being made. */
export async function listPlaces(
	url: string,
	words: string,
	allUsers: boolean,
	wordsOnly = false
): Promise<Order<{ id: string }>> {
	const params = new URL(url, 'http://lekto').searchParams;
	const searching = words.trim() !== '';
	const base = apiQuery(parseFilters(params), allUsers);
	const sort = sortOf(params, searching);
	if (searching) {
		const places: { id: string }[] = [];
		for (let offset = 0; offset < SEARCH_PLACES_MAX; offset += SEARCH_PAGE_MAX) {
			const data = await unwrap(
				api.POST('/api/v1/documents/search', {
					params: {
						query: {
							...base,
							// A search never sorts by a field (`sortOf`).
							sort: sort as Exclude<Sort, FieldSort>,
							offset,
							limit: SEARCH_PAGE_MAX,
							semantic_ratio: wordsOnly ? 0 : undefined
						}
					},
					body: { q: words }
				})
			);
			places.push(...data.items.map((hit) => ({ id: hit.document.id })));
			if (data.items.length < SEARCH_PAGE_MAX) break;
		}
		return { places, total: places.length };
	}
	const selected = selectionOf(params);
	const { ids, total } = await unwrap(
		api.GET('/api/v1/documents/order', {
			params: {
				query: {
					...base,
					ids: selected.length > 0 ? selected : undefined,
					sort: sort as ListSort,
					sort_field_id: sortFieldOf(params, false) ?? undefined
				}
			}
		})
	);
	return { places: ids.map((id) => ({ id })), total };
}
