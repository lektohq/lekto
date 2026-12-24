/**
 * The filters of the document view (list and search), as they stand in the page's URL. No lane
 * (the API keeps the filter).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import type { components } from '#lib/api/schema.ts';
import { BASE } from '#lib/base.ts';
import { isIsoDay, isoDayLocal, lastDayOfMonth, pad2 } from '#lib/dates.ts';

/** A kind a document may also lack (`without`): a contact, a type, a topic, tags. */
export type Without = components['schemas']['Without'];
export const WITHOUT: readonly Without[] = ['contact', 'document_type', 'topic', 'tags'];

/** The hidden documents: left out (`false`, as by default), only they (`true`), or either
 * (`any`). */
export type HiddenFilter = components['schemas']['HiddenFilter'];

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
	/** None of them, each of a list above (a document without one of the kind stays); a group,
	 * topic or tag with those below it. */
	notContacts: string[];
	notTypes: string[];
	notTags: string[];
	notContactGroups: string[];
	notTypeGroups: string[];
	notTopics: string[];
	notSpaces: string[];
	/** Kinds a document may also lack: with values of the kind chosen one of them or none;
	 * without, only the documents with none (tags: all the chosen ones, or none at all). */
	without: Without[];
	/** Only the documents that stand open in the user's inbox (true), or those that do not
	 * (false); the row "Status". */
	inbox: boolean | null;
	/** Only the documents with a resubmission (true), or those without (false); the row
	 * "Status". A reader's documents have none. */
	resubmission: boolean | null;
	/** Only the documents whose retention date is today or before (true), or the others
	 * (false); the row "Status". */
	expired: boolean | null;
	/** The hidden documents; the row "Status". */
	hidden: HiddenFilter;
	/** Conditions as the rules have them, by their reference (`POST /documents/conditions`):
	 * their values never stand in an address. */
	conditions: string | null;
	/** Documents with a value for this field (the link of a field's use; the bar offers the
	 * conditions for it). */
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
	 * when they are the days of a quick pick today (the bar of a year). */
	period: RelativePeriod | null;
	/** Facts the document has, each as `kind:ref` (no ref for any value); all (the link of an
	 * open identifier; the bar offers the conditions for it). */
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
	notContacts: [],
	notTypes: [],
	notTags: [],
	notContactGroups: [],
	notTypeGroups: [],
	notTopics: [],
	notSpaces: [],
	without: [],
	inbox: null,
	resubmission: null,
	expired: null,
	hidden: 'false',
	conditions: null,
	field: null,
	fieldFrom: null,
	fieldTo: null,
	dateFrom: null,
	dateTo: null,
	period: null,
	facts: []
};

/** The row of the filter bar a value stands in (web/DESIGN.md, "Filter bar"), in its order. */
export const FILTER_ROWS = [
	'period',
	'contact',
	'type',
	'topic',
	'tags',
	'space',
	'status',
	'conditions'
] as const;
export type FilterKind = (typeof FILTER_ROWS)[number];

/** The row of each kind a document may lack. */
export const WITHOUT_ROWS: Record<Without, FilterKind> = {
	contact: 'contact',
	document_type: 'type',
	topic: 'topic',
	tags: 'tags'
};

/** Every value of the filters, the one place that lists them: the row of the filter bar it
 * stands in, whose values go together (a field's period with the field, a quick pick with its
 * days: `cleared`), its parameter in the address, and for a list of ids its names in the API's
 * query and in a lens. The lists of ids stand in the order of their chips, those left out after
 * the chosen of their kind. `without` stands in the row of each kind it names (`WITHOUT_ROWS`).
 * A key of `Filters` missing here fails the type check. */
export const FILTER_KINDS = {
	contactGroups: {
		row: 'contact',
		param: 'contact_group',
		api: 'contact_group_id',
		lens: 'contact_group_ids'
	},
	notContactGroups: {
		row: 'contact',
		param: 'not_contact_group',
		api: 'not_contact_group_id',
		lens: 'not_contact_group_ids'
	},
	contacts: { row: 'contact', param: 'contact', api: 'contact_id', lens: 'contact_ids' },
	notContacts: {
		row: 'contact',
		param: 'not_contact',
		api: 'not_contact_id',
		lens: 'not_contact_ids'
	},
	typeGroups: {
		row: 'type',
		param: 'type_group',
		api: 'document_type_group_id',
		lens: 'document_type_group_ids'
	},
	notTypeGroups: {
		row: 'type',
		param: 'not_type_group',
		api: 'not_document_type_group_id',
		lens: 'not_document_type_group_ids'
	},
	types: { row: 'type', param: 'type', api: 'document_type_id', lens: 'document_type_ids' },
	notTypes: {
		row: 'type',
		param: 'not_type',
		api: 'not_document_type_id',
		lens: 'not_document_type_ids'
	},
	topics: { row: 'topic', param: 'topic', api: 'topic_id', lens: 'topic_ids' },
	notTopics: { row: 'topic', param: 'not_topic', api: 'not_topic_id', lens: 'not_topic_ids' },
	tags: { row: 'tags', param: 'tag', api: 'tag_id', lens: 'tag_ids' },
	notTags: { row: 'tags', param: 'not_tag', api: 'not_tag_id', lens: 'not_tag_ids' },
	spaces: { row: 'space', param: 'space', api: 'space_id', lens: 'space_ids' },
	notSpaces: { row: 'space', param: 'not_space', api: 'not_space_id', lens: 'not_space_ids' },
	without: { row: null, param: 'without' },
	inbox: { row: 'status', param: 'in_inbox' },
	resubmission: { row: 'status', param: 'resubmission' },
	expired: { row: 'status', param: 'expired' },
	hidden: { row: 'status', param: 'hidden' },
	conditions: { row: 'conditions', param: 'conditions' },
	field: { row: 'conditions', param: 'field' },
	fieldFrom: { row: 'conditions', param: 'field_from' },
	fieldTo: { row: 'conditions', param: 'field_to' },
	facts: { row: 'conditions', param: 'fact' },
	dateFrom: { row: 'period', param: 'date_from' },
	dateTo: { row: 'period', param: 'date_to' },
	period: { row: 'period', param: 'period' }
} as const satisfies Record<
	keyof Filters,
	{ row: FilterKind | null; param: string; api?: string; lens?: string }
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

/** The lists that choose values, each with the list that leaves its values out. */
export const LEFT_OUT = {
	contactGroups: 'notContactGroups',
	contacts: 'notContacts',
	typeGroups: 'notTypeGroups',
	types: 'notTypes',
	topics: 'notTopics',
	tags: 'notTags',
	spaces: 'notSpaces'
} as const satisfies Partial<Record<IdList, IdList>>;
export type ChosenList = keyof typeof LEFT_OUT;

/** How a value of a list stands (web/DESIGN.md, "Filter bar"): chosen (`on`), left out
 * (`not`), or neither (null). */
export type ValueState = 'on' | 'not' | null;

export function stateOf(filters: Filters, list: ChosenList, id: string): ValueState {
	if (filters[list].includes(id)) return 'on';
	return filters[LEFT_OUT[list]].includes(id) ? 'not' : null;
}

/** A state one step on, as a tap moves it: neither → chosen → left out → neither. */
export function nextState(state: ValueState): ValueState {
	if (state === null) return 'on';
	return state === 'on' ? 'not' : null;
}

/** `list` with the value `id` in `state`. */
export function withState(
	filters: Filters,
	list: ChosenList,
	id: string,
	state: ValueState
): Partial<Filters> {
	const chosen = filters[list].filter((entry) => entry !== id);
	const left = filters[LEFT_OUT[list]].filter((entry) => entry !== id);
	if (state === 'on') chosen.push(id);
	else if (state === 'not') left.push(id);
	return { [list]: chosen, [LEFT_OUT[list]]: left };
}

/** A value of `list` one step on. */
export function stepped(filters: Filters, list: ChosenList, id: string): Partial<Filters> {
	return withState(filters, list, id, nextState(stateOf(filters, list, id)));
}

/** The filters with documents that lack `kind` taken too, or no longer. */
export function withWithout(filters: Filters, kind: Without, taken: boolean): Filters {
	const rest = filters.without.filter((entry) => entry !== kind);
	return { ...filters, without: taken ? [...rest, kind] : rest };
}

/** The filters without any value of `row`: its lists empty, and what goes with them. */
export function cleared(filters: Filters, row: FilterKind): Filters {
	const empty = (Object.keys(FILTER_KINDS) as (keyof Filters)[]).filter(
		(key) => FILTER_KINDS[key].row === row
	);
	return {
		...filters,
		...Object.fromEntries(empty.map((key) => [key, NO_FILTERS[key]])),
		without: filters.without.filter((kind) => WITHOUT_ROWS[kind] !== row)
	};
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
	const yesNo = (key: string) =>
		params.get(key) === 'true' ? true : params.get(key) === 'false' ? false : null;
	const hidden = params.get('hidden');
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
		facts: all('fact'),
		without: WITHOUT.filter((kind) => params.getAll('without').includes(kind)),
		inbox: yesNo('in_inbox'),
		resubmission: yesNo('resubmission'),
		expired: yesNo('expired'),
		hidden: hidden === 'true' || hidden === 'any' ? hidden : 'false',
		conditions: params.get('conditions') || null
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
	for (const kind of filters.without) params.append('without', kind);
	if (filters.inbox !== null) params.set('in_inbox', String(filters.inbox));
	if (filters.resubmission !== null) params.set('resubmission', String(filters.resubmission));
	if (filters.expired !== null) params.set('expired', String(filters.expired));
	if (filters.hidden !== 'false') params.set('hidden', filters.hidden);
	if (filters.conditions) params.set('conditions', filters.conditions);
	return params;
}

/** The address of the documents list with `filter` alone, for a link to it; `more`: what else the
 * list reads from its address (its layout). */
export function documentsLink(filter: Partial<Filters>, more: Record<string, string> = {}): string {
	const params = writeFilters(new URLSearchParams(), { ...NO_FILTERS, ...filter });
	for (const [name, value] of Object.entries(more)) params.set(name, value);
	return `${BASE}/documents?${params}`;
}

/** The query of the API for these filters; `allUsers` from the scope setting. */
export function apiQuery(filters: Filters, allUsers = false) {
	const list = <T>(ids: T[]) => (ids.length > 0 ? ids : undefined);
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
		without: list(filters.without),
		in_inbox: filters.inbox ?? undefined,
		resubmission: filters.resubmission ?? undefined,
		expired: filters.expired ?? undefined,
		hidden: filters.hidden === 'false' ? undefined : filters.hidden,
		conditions: filters.conditions ?? undefined,
		all_users: allUsers || undefined
	};
}

/** Whether a filter narrows the list, or widens it to the hidden documents. */
export function isFiltered(filters: Filters): boolean {
	return Boolean(
		filters.field ||
		filters.dateFrom ||
		filters.dateTo ||
		filters.facts.length > 0 ||
		filters.without.length > 0 ||
		filters.inbox !== null ||
		filters.resubmission !== null ||
		filters.expired !== null ||
		filters.hidden !== 'false' ||
		filters.conditions !== null ||
		ID_LISTS.some((list) => filters[list].length > 0)
	);
}

/** The filters with `field` as their field (null: none). The period of a field's values belongs
 * to that field: another field, or none, lets it go, also where it comes from the search of the
 * bar or a chip. Every way of choosing a field goes through here. */
export function withField(filters: Filters, field: string | null): Filters {
	if (field !== null && field === filters.field) return filters;
	return { ...filters, field, fieldFrom: null, fieldTo: null };
}

/** The period of a field's values from what a `PeriodInput` gives: an empty day is open, days
 * the wrong way round are taken the right way. */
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
			// The day after the same day a year before, the 28th of February for the 29th, as the
			// core reckons it (`RelativePeriod.period`).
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
