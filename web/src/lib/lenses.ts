/**
 * Lenses: a user's saved looks at the documents. Opening one writes its filters and sort into
 * the URL of the documents (with `lens=<id>`), a fact's value by its reference; a relative
 * period by its name (`period=last_year`). Its words go into the history entry, never into the
 * URL (`lib/words.ts`). Saving takes them from there again: a period chosen as a quick pick
 * stays relative, days chosen as such (the bar of a year) stay those days, also when they are
 * the days of a quick pick today. Its conditions stand in the URL by their reference, which the
 * lens gives with them (`conditions_ref`); saving takes them as written from that reference.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */

import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { everyOf } from '#lib/every-of.ts';
import { learnRefs, type NamedRef } from '#lib/fact-refs.svelte.ts';
import {
	conditionsOfRef,
	learnConditions,
	type FilterConditions
} from '#lib/filter-conditions.svelte.ts';
import { factFilter, parseFactFilter } from '#lib/facts.ts';
import { isKind } from '#lib/identifiers.ts';
import {
	apiQuery,
	FILTER_KINDS,
	ID_LISTS,
	NO_FILTERS,
	quickPick,
	writeFilters,
	type Filters,
	type IdList,
	type NamedLists
} from '#lib/filters.ts';
import { m } from '#lib/paraglide/messages.js';

/** What the API takes of a lens (`tests/api-limits.test.ts`): its name, the fields its cards show. */
export const LENS_LIMITS = { name: 100, cardFields: 3 } as const;

export type Lens = components['schemas']['LensOut'];
export type LensFilter = components['schemas']['LensFilterBody'];
/** The filters of a lens as it is read (each fact with its value) or as it is written. */
type AnyLensFilter = LensFilter | Lens['filter'];
export type LensSort = components['schemas']['LensSort'];
export type Grouping = components['schemas']['Grouping'];

export const GROUPINGS = everyOf<Grouping>()(['none', 'month', 'due', 'document_type', 'contact']);
export const GROUPING_LABELS: Record<Grouping, () => string> = {
	none: m.lens_grouping_none,
	month: m.lens_grouping_month,
	due: m.lens_grouping_due,
	document_type: m.lens_grouping_document_type,
	contact: m.lens_grouping_contact
};

/** The filters a lens keeps, as of `today`, an ISO day (a moving period as its days). */
export function filtersOf(filter: AnyLensFilter, today: string): Filters {
	const period = filter.document_period
		? quickPick(filter.document_period, today)
		: {
				dateFrom: filter.document_date_from ?? null,
				dateTo: filter.document_date_to ?? null,
				period: null
			};
	const lists = filter as NamedLists<'lens', string[]>;
	return {
		...(Object.fromEntries(
			ID_LISTS.map((list) => [list, lists[FILTER_KINDS[list].lens] ?? []])
		) as Pick<Filters, IdList>),
		field: filter.field_id ?? null,
		fieldFrom: filter.field_from ?? null,
		fieldTo: filter.field_to ?? null,
		...period,
		facts: (filter.facts ?? []).map((fact) => factFilter(fact.kind, fact.ref ?? null)),
		without: [...(filter.without ?? [])],
		inbox: filter.in_inbox ?? null,
		resubmission: filter.resubmission ?? null,
		expired: filter.expired ?? null,
		hidden: filter.hidden ?? 'false',
		conditions: 'conditions_ref' in filter ? (filter.conditions_ref ?? null) : null
	};
}

/** The filters of `lens` as of `today`. */
export function lensFilters(lens: Lens, today: string): Filters {
	return filtersOf(lens.filter, today);
}

/** Learn from `lenses` on their way the values of their facts and their conditions, for the
 * labels of the filter (`fact-refs`, `filter-conditions`); passes them on. */
export function learnLensFacts(lenses: Promise<Lens[]>): Promise<Lens[]> {
	const facts = learnRefs(lenses, (found) =>
		found
			.flatMap((lens) => lens.filter.facts ?? [])
			.flatMap(({ kind, ref, value }): NamedRef[] =>
				kind && ref && value ? [{ kind, ref, value }] : []
			)
	);
	return learnConditions(facts, (found) =>
		found.flatMap(({ filter }) =>
			filter.conditions && filter.conditions_ref ? [[filter.conditions_ref, filter.conditions]] : []
		)
	);
}

/** The query of the documents page that opens `lens` as of `today`; its words go with it into
 * the history entry (`lens.query`). */
export function lensParams(lens: Lens, today: string): URLSearchParams {
	const params = writeFilters(new URLSearchParams({ lens: lens.id }), lensFilters(lens, today));
	if (lens.sort) params.set('sort', lens.sort);
	if (lens.sort_field_id) params.set('sort_field', lens.sort_field_id);
	return params;
}

/** Whether a lens can keep `filters` now: their conditions are read (`filter-conditions`); not
 * while the API is still asked, not where it refused them (`lensUnreadable`). */
export function lensReady(filters: Filters): boolean {
	return filters.conditions === null || Boolean(conditionsOfRef(filters.conditions));
}

/** Whether the conditions of `filters` cannot be read (another user's, damaged, sealed with an
 * older key): a lens would lose them, so it keeps none of these filters. */
export function lensUnreadable(filters: Filters): boolean {
	return filters.conditions !== null && conditionsOfRef(filters.conditions) === null;
}

/** `filters` as a lens keeps them: a quick pick as that, other periods as days, the conditions
 * as written (none while they are not read: `lensReady`). */
export function lensFilter(filters: Filters): LensFilter {
	const relative = filters.period;
	const conditions: FilterConditions | null =
		filters.conditions === null ? null : (conditionsOfRef(filters.conditions) ?? null);
	return {
		...(Object.fromEntries(
			ID_LISTS.map((list) => [FILTER_KINDS[list].lens, filters[list]])
		) as NamedLists<'lens', string[]>),
		field_id: filters.field,
		field_from: filters.field ? filters.fieldFrom : null,
		field_to: filters.field ? filters.fieldTo : null,
		document_date_from: relative ? null : filters.dateFrom,
		document_date_to: relative ? null : filters.dateTo,
		document_period: relative,
		// A kind this UI does not know (an old link) the lens does not keep.
		facts: filters.facts.flatMap((fact) => {
			const { kind, ref } = parseFactFilter(fact);
			return isKind(kind) ? [{ kind, ref }] : [];
		}),
		without: [...filters.without],
		in_inbox: filters.inbox,
		resubmission: filters.resubmission,
		expired: filters.expired,
		hidden: filters.hidden,
		conditions
	};
}

/** Whether the page (`params`, `words`) shows other filters, words or another sort than `lens`
 * as of `today`; the order of repeated values does not count, nor does the page of the list one
 * has turned to (`page`). */
export function lensDiffers(
	lens: Lens,
	params: URLSearchParams,
	words: string,
	today: string
): boolean {
	if (words !== (lens.query ?? '')) return true;
	const wanted = lensParams(lens, today);
	const keys = new Set([...wanted.keys(), ...params.keys()]);
	keys.delete('lens');
	keys.delete('page');
	const values = (from: URLSearchParams, key: string) => from.getAll(key).toSorted().join('\n');
	return [...keys].some((key) => values(wanted, key) !== values(params, key));
}

/** How many documents a lens shows today (null: all documents): with words, as the search by
 * words alone estimates them (no embedding for a count); else as `countOf` counts its filters. */
export async function lensCount(
	lens: Lens | null,
	today: string,
	allUsers: boolean,
	countOf: (query: ReturnType<typeof apiQuery>) => Promise<{ total: number }>
): Promise<number> {
	const query = apiQuery(lens ? lensFilters(lens, today) : NO_FILTERS, allUsers);
	if (lens?.query) {
		const found = await unwrap(
			api.POST('/api/v1/documents/search', {
				params: { query: { ...query, limit: 1, semantic_ratio: 0 } },
				body: { q: lens.query }
			})
		);
		return found.estimated_total;
	}
	return (await countOf(query)).total;
}
