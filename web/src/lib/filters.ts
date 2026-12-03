/**
 * The filters of the document view (list and search), as they stand in the page's URL. No lane:
 * where a document stands is the inbox's matter (the API keeps the filter).
 */
import { isIsoDay, isoDayLocal, lastDayOfMonth, pad2 } from '#lib/dates.ts';

export interface Filters {
	/** One of them (each repeats in the URL). */
	contacts: string[];
	types: string[];
	/** Each with the tags below it; all of them. */
	tags: string[];
	/** Documents whose contact (type) is in each group or one below it. */
	contactGroups: string[];
	typeGroups: string[];
	/** Documents with one of these topics or one below it (a document has one topic). */
	topics: string[];
	/** One of them. */
	spaces: string[];
	/** Documents with a value for this field. */
	field: string | null;
	/** The value of that field (a date or a period) shares a day with these, both days included
	 * (ISO days; either open); only with `field`. */
	fieldFrom: string | null;
	fieldTo: string | null;
	/** The document date lies between them, both days included (ISO days; either open). */
	dateFrom: string | null;
	dateTo: string | null;
	/** A quick pick of the period, which moves with the day ("last year"); `dateFrom` and
	 * `dateTo` then hold its days as of today. Null: the days are meant as they stand, also
	 * when they are the days of a quick pick today (the tile of a year). */
	period: RelativePeriod | null;
	/** Facts the document has, each as `kind:value:role` (any part empty for any); all. */
	facts: string[];
}

export const NO_FILTERS: Filters = {
	contacts: [],
	types: [],
	tags: [],
	contactGroups: [],
	typeGroups: [],
	topics: [],
	spaces: [],
	field: null,
	fieldFrom: null,
	fieldTo: null,
	dateFrom: null,
	dateTo: null,
	period: null,
	facts: []
};

/** The row of the filter bar a value stands in (web/DESIGN.md, "Filter bar"), in its order. */
export const FILTER_ROWS = ['period', 'contact', 'type', 'topic', 'tags', 'more'] as const;
export type FilterKind = (typeof FILTER_ROWS)[number];

/** Every value of the filters, the one place that lists them: the row of the filter bar it
 * stands in, whose values go together (a field's period with the field, a quick pick with its
 * days: `cleared`), its parameter in the address, and for a list of ids its names in the API's
 * query and in a lens. The lists of ids stand in the order of their chips. A key of `Filters`
 * missing here fails the type check. */
export const FILTER_KINDS = {
	contactGroups: {
		row: 'contact',
		param: 'contact_group',
		api: 'contact_group_id',
		lens: 'contact_group_ids'
	},
	contacts: { row: 'contact', param: 'contact', api: 'contact_id', lens: 'contact_ids' },
	typeGroups: {
		row: 'type',
		param: 'type_group',
		api: 'document_type_group_id',
		lens: 'document_type_group_ids'
	},
	types: { row: 'type', param: 'type', api: 'document_type_id', lens: 'document_type_ids' },
	topics: { row: 'topic', param: 'topic', api: 'topic_id', lens: 'topic_ids' },
	tags: { row: 'tags', param: 'tag', api: 'tag_id', lens: 'tag_ids' },
	spaces: { row: 'more', param: 'space', api: 'space_id', lens: 'space_ids' },
	field: { row: 'more', param: 'field' },
	fieldFrom: { row: 'more', param: 'field_from' },
	fieldTo: { row: 'more', param: 'field_to' },
	facts: { row: 'more', param: 'fact' },
	dateFrom: { row: 'period', param: 'date_from' },
	dateTo: { row: 'period', param: 'date_to' },
	period: { row: 'period', param: 'period' }
} as const satisfies Record<
	keyof Filters,
	{ row: FilterKind; param: string; api?: string; lens?: string }
>;
type Kinds = typeof FILTER_KINDS;

/** The filters that hold a list of ids (one of them must match; of the tags all). */
export type IdList = {
	[K in keyof Kinds]: Kinds[K] extends { api: string } ? K : never;
}[keyof Kinds];
export const ID_LISTS = (Object.keys(FILTER_KINDS) as (keyof Kinds)[]).filter(
	(key): key is IdList => 'api' in FILTER_KINDS[key]
);
/** The lists of ids by the names `name` gives them (`api`, `lens`). */
export type NamedLists<Name extends 'api' | 'lens', Value> = {
	[K in IdList as Kinds[K][Name]]?: Value;
};

/** The filters without any value of `row`: its lists empty, and what goes with them. */
export function cleared(filters: Filters, row: FilterKind): Filters {
	const empty = (Object.keys(FILTER_KINDS) as (keyof Filters)[]).filter(
		(key) => FILTER_KINDS[key].row === row
	);
	return { ...filters, ...Object.fromEntries(empty.map((key) => [key, NO_FILTERS[key]])) };
}

/** The filters in `params`; empty values (`?contact=`) count as none, a value given twice
 * (`?contact=c1&contact=c1`, in a link written by hand) once: each value is one chip, and a list
 * names it once. Whom the list covers is no filter but a setting (`scope`). A quick pick of
 * the period stands as its name (`period=last_year`) and means its days as of `today`; it
 * counts before days beside it. */
export function parseFilters(params: URLSearchParams, today: Date = new Date()): Filters {
	const all = (key: string) => [...new Set(params.getAll(key).filter((value) => value !== ''))];
	const period = RELATIVE_PERIODS.find((known) => known === params.get('period')) ?? null;
	const field = params.get('field') || null;
	const days = period
		? relativePeriod(period, today)
		: { dateFrom: day(params.get('date_from')), dateTo: day(params.get('date_to')) };
	return {
		...(Object.fromEntries(ID_LISTS.map((list) => [list, all(FILTER_KINDS[list].param)])) as Pick<
			Filters,
			IdList
		>),
		field,
		fieldFrom: field ? day(params.get('field_from')) : null,
		fieldTo: field ? day(params.get('field_to')) : null,
		...days,
		period,
		facts: all('fact')
	};
}

/** Write the filters into `params` (other parameters stay). */
export function writeFilters(params: URLSearchParams, filters: Filters): URLSearchParams {
	for (const { param } of Object.values(FILTER_KINDS)) params.delete(param);
	for (const list of ID_LISTS) {
		for (const id of filters[list]) params.append(FILTER_KINDS[list].param, id);
	}
	if (filters.field) {
		params.set('field', filters.field);
		if (filters.fieldFrom) params.set('field_from', filters.fieldFrom);
		if (filters.fieldTo) params.set('field_to', filters.fieldTo);
	}
	if (filters.period) {
		params.set('period', filters.period);
	} else {
		if (filters.dateFrom) params.set('date_from', filters.dateFrom);
		if (filters.dateTo) params.set('date_to', filters.dateTo);
	}
	for (const fact of filters.facts) params.append('fact', fact);
	return params;
}

/** The query of the API for these filters; `allUsers` from the scope setting. */
export function apiQuery(filters: Filters, allUsers = false) {
	const list = (ids: string[]) => (ids.length > 0 ? ids : undefined);
	const lists = Object.fromEntries(
		ID_LISTS.map((key) => [FILTER_KINDS[key].api, list(filters[key])])
	) as NamedLists<'api', string[]>;
	return {
		...lists,
		field_id: filters.field ?? undefined,
		field_from: (filters.field && filters.fieldFrom) || undefined,
		field_to: (filters.field && filters.fieldTo) || undefined,
		document_date_from: filters.dateFrom ?? undefined,
		document_date_to: filters.dateTo ?? undefined,
		fact: list(filters.facts),
		all_users: allUsers || undefined
	};
}

/** Whether a filter narrows the list. */
export function isFiltered(filters: Filters): boolean {
	return Boolean(
		filters.field ||
		filters.dateFrom ||
		filters.dateTo ||
		filters.facts.length > 0 ||
		ID_LISTS.some((list) => filters[list].length > 0)
	);
}

/** The filters with `field` as their field (null: none). The period of a field's values belongs
 * to that field: another field, or none, lets it go, also where it comes from the search of the
 * bar or a chip (the API refuses a period for a field without dates, `field_filter_not_dated`).
 * Every way of choosing a field goes through here. */
export function withField(filters: Filters, field: string | null): Filters {
	if (field !== null && field === filters.field) return filters;
	return { ...filters, field, fieldFrom: null, fieldTo: null };
}

/** The period of a field's values from what a `PeriodInput` gives: an empty day is open, days
 * the wrong way round are taken the right way (the API refuses a start after the end). */
export function fieldValues(start: string, end: string): Pick<Filters, 'fieldFrom' | 'fieldTo'> {
	const from = day(start);
	const to = day(end);
	return from && to && to < from
		? { fieldFrom: to, fieldTo: from }
		: { fieldFrom: from, fieldTo: to };
}

/** A whole year or month of the document date, as the filters hold it. */
export function yearPeriod(year: number): Pick<Filters, 'dateFrom' | 'dateTo'> {
	return { dateFrom: `${year}-01-01`, dateTo: `${year}-12-31` };
}

/** `month` as `2026-09`. */
export function monthPeriod(month: string): Pick<Filters, 'dateFrom' | 'dateTo'> {
	const [year, number] = month.split('-').map(Number);
	return { dateFrom: `${month}-01`, dateTo: `${month}-${pad2(lastDayOfMonth(year, number))}` };
}

/** A period that moves with the day: the quick picks of the filters, as the address and a lens
 * keep them. */
export type RelativePeriod = 'this_year' | 'last_12_months' | 'last_year';
export const RELATIVE_PERIODS: readonly RelativePeriod[] = [
	'this_year',
	'last_12_months',
	'last_year'
];

/** The days of `period` as of `today`: this or last year, or the twelve months up to today. */
export function relativePeriod(
	period: RelativePeriod,
	today: Date
): Pick<Filters, 'dateFrom' | 'dateTo'> {
	const year = today.getFullYear();
	switch (period) {
		case 'this_year':
			return yearPeriod(year);
		case 'last_year':
			return yearPeriod(year - 1);
		case 'last_12_months': {
			// The day after the same day a year before, the 28th of February for the 29th: as the
			// core reckons it (`RelativePeriod.period`), which a lens's numbers and MCP use (WT3-05).
			const day = Math.min(today.getDate(), lastDayOfMonth(year - 1, today.getMonth() + 1));
			const start = new Date(year - 1, today.getMonth(), day + 1);
			return { dateFrom: isoDayLocal(start), dateTo: null };
		}
	}
}

/** The filters with a quick pick as their period: its name and its days as of `today`. */
export function quickPick(
	period: RelativePeriod,
	today: Date
): Pick<Filters, 'dateFrom' | 'dateTo' | 'period'> {
	return { ...relativePeriod(period, today), period };
}

/** What the period of the filters is: a whole year, whole years from one to a later one, a whole
 * month, another span, or none. The one place that recognises them. */
export type PeriodChoice =
	| { kind: 'year'; year: number }
	| { kind: 'years'; from: number; to: number }
	| { kind: 'month'; month: string }
	| { kind: 'span'; from: string | null; to: string | null }
	| null;

export function periodOf(filters: Pick<Filters, 'dateFrom' | 'dateTo'>): PeriodChoice {
	const { dateFrom: from, dateTo: to } = filters;
	if (!from && !to) return null;
	if (from && to) {
		const first = Number(from.slice(0, 4));
		const last = Number(to.slice(0, 4));
		if (first <= last && yearPeriod(first).dateFrom === from && yearPeriod(last).dateTo === to) {
			return first === last
				? { kind: 'year', year: first }
				: { kind: 'years', from: first, to: last };
		}
		const month = monthPeriod(from.slice(0, 7));
		if (month.dateFrom === from && month.dateTo === to) {
			return { kind: 'month', month: from.slice(0, 7) };
		}
	}
	return { kind: 'span', from, to };
}

/** An ISO day, or null for anything else. */
function day(value: string | null): string | null {
	return value && isIsoDay(value) ? value : null;
}
