import { waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { filterChips } from '#lib/filter-chips.ts';
import { formatDate } from '#lib/i18n.ts';
import { filtersOf, lensFilter } from '#lib/lenses.ts';
import { NO_LOOKUP } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { periodLabel } from '#lib/period-label.ts';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import { knowConditions } from '#lib/testing/refs.ts';
import {
	apiQuery,
	cleared,
	stateOf,
	stepped,
	withWithout,
	FILTER_KINDS,
	ID_LISTS,
	isFiltered,
	monthPeriod,
	NO_FILTERS,
	parseFilters,
	periodOf,
	quickPick,
	withField,
	writeFilters,
	yearPeriod,
	type Filters,
	type IdList
} from './filters.ts';
import openapi from '../../openapi.json';

type Operations = Record<string, Record<string, { parameters?: { name: string; in: string }[] }>>;

describe('the kinds of the filters, listed once', () => {
	it('names every value of the filters', () => {
		expect(Object.keys(FILTER_KINDS).toSorted()).toEqual(Object.keys(NO_FILTERS).toSorted());
	});

	it.each(ID_LISTS)(
		'carries %s through the address, the API, a lens, its chips and its row',
		(list) => {
			const { param, api, lens, row } = FILTER_KINDS[list];
			const filters = parseFilters(
				new URLSearchParams([
					[param, 'x1'],
					[param, 'x2']
				])
			);
			expect(filters).toEqual({ ...NO_FILTERS, [list]: ['x1', 'x2'] });
			expect(isFiltered(filters)).toBe(true);
			expect(writeFilters(new URLSearchParams(), filters).getAll(param)).toEqual(['x1', 'x2']);
			expect(apiQuery(filters)).toMatchObject({ [api]: ['x1', 'x2'] });
			expect(lensFilter(filters)).toMatchObject({ [lens]: ['x1', 'x2'] });
			expect(filtersOf(lensFilter(filters), '2026-09-15')).toEqual(filters);
			expect(filterChips(filters, NO_LOOKUP).map((chip) => [chip.kind, chip.name])).toEqual([
				[row, 'x1'],
				[row, 'x2']
			]);
			expect(cleared(filters, row)).toEqual(NO_FILTERS);
		}
	);

	it('lets go of a row with what goes with it, and of nothing else', () => {
		const today = '2026-09-15';
		const filters: Filters = {
			...NO_FILTERS,
			...quickPick('last_year', today),
			contacts: ['c1'],
			spaces: ['s1'],
			field: 'f1',
			fieldFrom: '2026-01-01',
			facts: ['invoice_number']
		};
		expect(cleared(filters, 'conditions')).toEqual({
			...NO_FILTERS,
			...quickPick('last_year', today),
			contacts: ['c1'],
			spaces: ['s1']
		});
		expect(cleared(filters, 'period')).toEqual({
			...filters,
			dateFrom: null,
			dateTo: null,
			period: null
		});
		expect(cleared(filters, 'contact')).toEqual({ ...filters, contacts: [] });
	});
});

describe('the filters each address takes', () => {
	// Every address the filters go to (`apiQuery`) takes each of them: a parameter it does not
	// know it lets go without a word, and it finds more than the list does.
	const addresses = [
		['get', '/api/v1/documents'],
		['get', '/api/v1/documents/count'],
		['get', '/api/v1/documents/sums'],
		['get', '/api/v1/documents/facets'],
		['post', '/api/v1/documents/search'],
		['get', '/api/v1/documents/stream'],
		['post', '/api/v1/documents/bulk']
	] as const;
	it.each(addresses)('%s %s takes every filter', (method, path) => {
		const operation = (openapi.paths as unknown as Operations)[path][method];
		const taken = new Set(
			(operation.parameters ?? []).filter((item) => item.in === 'query').map((item) => item.name)
		);
		const sent = Object.keys(apiQuery(NO_FILTERS, true));
		expect(sent.filter((name) => !taken.has(name))).toEqual([]);
	});
});

describe('filters in the URL', () => {
	it('reads and writes all of them', () => {
		const params = new URLSearchParams(
			'contact=c1&contact=c2&type=t1&tag=a&tag=b&contact_group=g1&type_group=g2&type_group=g3' +
				'&space=d1&lane=red&lane=bogus&field=f1&topic=p1&topic=p2&date_from=2026-09-01' +
				'&date_to=2026-09-30&q=x&fact=invoice_number:4711:refers&fact=::own' +
				'&not_contact=c3&not_tag=n&without=topic&without=bogus&without=contact' +
				'&in_inbox=false&conditions=r1'
		);
		const filters = parseFilters(params);
		expect(filters).toEqual({
			...NO_FILTERS,
			notContacts: ['c3'],
			notTags: ['n'],
			// In the order of the kinds, whatever the address's.
			without: ['contact', 'topic'],
			inbox: false,
			conditions: 'r1',
			contacts: ['c1', 'c2'],
			types: ['t1'],
			tags: ['a', 'b'],
			contactGroups: ['g1'],
			typeGroups: ['g2', 'g3'],
			topics: ['p1', 'p2'],
			spaces: ['d1'],
			field: 'f1',
			fieldFrom: null,
			fieldTo: null,
			dateFrom: '2026-09-01',
			dateTo: '2026-09-30',
			period: null,
			facts: ['invoice_number:4711:refers', '::own']
		});
		// The archive has no lanes; an older link's lane narrows nothing.
		expect(apiQuery(filters)).not.toHaveProperty('lane');
		const out = writeFilters(new URLSearchParams('q=x&tag=old&contact_group=old'), filters);
		expect(out.getAll('contact')).toEqual(['c1', 'c2']);
		expect(out.getAll('tag')).toEqual(['a', 'b']);
		expect(out.getAll('contact_group')).toEqual(['g1']);
		expect(out.getAll('type_group')).toEqual(['g2', 'g3']);
		expect(out.get('date_from')).toBe('2026-09-01');
		expect(out.getAll('not_contact')).toEqual(['c3']);
		expect(out.getAll('without')).toEqual(['contact', 'topic']);
		expect(out.get('in_inbox')).toBe('false');
		expect(out.get('conditions')).toBe('r1');
		expect(apiQuery(filters)).toMatchObject({
			not_contact_id: ['c3'],
			not_tag_id: ['n'],
			without: ['contact', 'topic'],
			in_inbox: false,
			conditions: 'r1'
		});
		// Several contacts, types, spaces or topics: one of them.
		expect(apiQuery(filters).contact_id).toEqual(['c1', 'c2']);
		expect(apiQuery(filters).document_type_id).toEqual(['t1']);
		expect(apiQuery(filters).space_id).toEqual(['d1']);
		expect(apiQuery(filters).contact_group_id).toEqual(['g1']);
		expect(apiQuery(filters).document_type_group_id).toEqual(['g2', 'g3']);
		expect(out.getAll('topic')).toEqual(['p1', 'p2']);
		expect(apiQuery(filters).topic_id).toEqual(['p1', 'p2']);
		expect(apiQuery(filters).document_date_from).toBe('2026-09-01');
		expect(apiQuery(filters).document_date_to).toBe('2026-09-30');
		expect(out.get('q')).toBe('x');
		// Facts: all of them.
		expect(out.getAll('fact')).toEqual(['invoice_number:4711:refers', '::own']);
		expect(apiQuery(filters).fact).toEqual(['invoice_number:4711:refers', '::own']);
		// Whom the list covers is a setting, not part of the link.
		expect(out.has('all')).toBe(false);
		expect(apiQuery(filters, true).all_users).toBe(true);
		expect(apiQuery(filters).all_users).toBeUndefined();
	});

	it("reads the period of a field's value only with the field", () => {
		const params = new URLSearchParams('field=f1&field_from=2026-07-01&field_to=2026-09-30');
		const filters = parseFilters(params);
		expect(filters).toEqual({
			...NO_FILTERS,
			field: 'f1',
			fieldFrom: '2026-07-01',
			fieldTo: '2026-09-30'
		});
		const out = writeFilters(new URLSearchParams('field_from=2020-01-01'), filters);
		expect(out.get('field_from')).toBe('2026-07-01');
		expect(out.get('field_to')).toBe('2026-09-30');
		expect(apiQuery(filters)).toMatchObject({
			field_id: 'f1',
			field_from: '2026-07-01',
			field_to: '2026-09-30'
		});
		// Without the field the days mean nothing.
		expect(parseFilters(new URLSearchParams('field_from=2026-07-01'))).toEqual(NO_FILTERS);
		const open = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-07-01' };
		expect(writeFilters(new URLSearchParams(), open).has('field_to')).toBe(false);
		expect(apiQuery(open).field_to).toBeUndefined();
	});

	it("lets the period of a field's values go with the field", () => {
		const dated = { ...NO_FILTERS, field: 'f1', fieldFrom: '2026-07-01', fieldTo: '2026-09-30' };
		// The same field keeps it; another one, or none, does not take it along.
		expect(withField(dated, 'f1')).toEqual(dated);
		expect(withField(dated, 'f2')).toEqual({ ...NO_FILTERS, field: 'f2' });
		expect(withField(dated, null)).toEqual(NO_FILTERS);
		expect(apiQuery(withField(dated, 'f2')).field_from).toBeUndefined();
	});

	it('takes a value given twice once, in the order it first came', () => {
		const params = new URLSearchParams(
			'contact=c1&contact=c2&contact=c1&tag=t1&tag=t1&type=y1&type=y1&space=s1&space=s1' +
				'&contact_group=g1&contact_group=g1&type_group=h1&type_group=h1&topic=o1&topic=o1' +
				'&fact=iban%3Ar1&fact=iban%3Ar1'
		);
		expect(parseFilters(params)).toEqual({
			...NO_FILTERS,
			contacts: ['c1', 'c2'],
			tags: ['t1'],
			types: ['y1'],
			spaces: ['s1'],
			contactGroups: ['g1'],
			typeGroups: ['h1'],
			topics: ['o1'],
			facts: ['iban:r1']
		});
	});

	it('leaves out what is not set', () => {
		expect(writeFilters(new URLSearchParams(), NO_FILTERS).toString()).toBe('');
		expect(apiQuery(NO_FILTERS)).toEqual({
			contact_id: undefined,
			document_type_id: undefined,
			tag_id: undefined,
			contact_group_id: undefined,
			document_type_group_id: undefined,
			topic_id: undefined,
			space_id: undefined,
			field_id: undefined,
			document_date_from: undefined,
			document_date_to: undefined,
			fact: undefined,
			all_users: undefined
		});
		expect(parseFilters(new URLSearchParams('contact_group=&contact=c1&field='))).toEqual({
			...NO_FILTERS,
			contacts: ['c1']
		});
		expect(isFiltered(NO_FILTERS)).toBe(false);
		expect(isFiltered({ ...NO_FILTERS, tags: ['a'] })).toBe(true);
		expect(isFiltered({ ...NO_FILTERS, contacts: ['c1'] })).toBe(true);
		expect(isFiltered({ ...NO_FILTERS, field: 'f1' })).toBe(true);
		expect(isFiltered({ ...NO_FILTERS, typeGroups: ['g1'] })).toBe(true);
		expect(isFiltered({ ...NO_FILTERS, topics: ['p1'] })).toBe(true);
		expect(isFiltered({ ...NO_FILTERS, dateTo: '2026-01-01' })).toBe(true);
	});

	it.each(['gestern', '2026-02-31', '2026-13-01', '0000-00-00'])(
		'leaves out %s, a day the calendar has not',
		(day) => {
			const dated = parseFilters(new URLSearchParams(`date_from=${day}&date_to=2026-09-30`));
			expect([dated.dateFrom, dated.dateTo]).toEqual([null, '2026-09-30']);
			const field = parseFilters(
				new URLSearchParams(`field=f1&field_from=2026-07-01&field_to=${day}`)
			);
			expect([field.fieldFrom, field.fieldTo]).toEqual(['2026-07-01', null]);
		}
	);

	it('takes a period written the wrong way round the right way', () => {
		const read = parseFilters(
			new URLSearchParams(
				'date_from=2026-09-30&date_to=2026-07-01&field=f1&field_from=2025-12-31&field_to=2025-01-01'
			)
		);
		expect(read).toMatchObject({
			dateFrom: '2026-07-01',
			dateTo: '2026-09-30',
			fieldFrom: '2025-01-01',
			fieldTo: '2025-12-31'
		});
	});

	it('reads a quick pick as its days of today, and writes it by its name', () => {
		const today = '2026-11-21';
		const read = parseFilters(new URLSearchParams('period=last_year'), today);
		expect(read).toMatchObject({
			dateFrom: '2025-01-01',
			dateTo: '2025-12-31',
			period: 'last_year'
		});
		// It moves with the day: the same address a year later.
		expect(parseFilters(new URLSearchParams('period=last_year'), '2027-01-01')).toMatchObject({
			dateFrom: '2026-01-01',
			dateTo: '2026-12-31'
		});
		expect(writeFilters(new URLSearchParams('date_from=2020-01-01'), read).toString()).toBe(
			'period=last_year'
		);
		// The same days chosen as such stay days.
		const days = parseFilters(
			new URLSearchParams('date_from=2025-01-01&date_to=2025-12-31'),
			today
		);
		expect(days.period).toBeNull();
		expect(writeFilters(new URLSearchParams('period=last_year'), days).toString()).toBe(
			'date_from=2025-01-01&date_to=2025-12-31'
		);
		// The quick pick counts before days beside it; an unknown one is none.
		expect(
			parseFilters(new URLSearchParams('period=this_year&date_from=2020-01-01'), today).dateFrom
		).toBe('2026-01-01');
		expect(parseFilters(new URLSearchParams('period=next_year'), today)).toMatchObject({
			dateFrom: null,
			period: null
		});
	});
});

describe('each value of the filters, through the address, the API and a lens', () => {
	const today = '2026-11-21';
	/** What a value set alone is, and the address it stands in. A value of `Filters` without its
	 * row here does not compile. */
	type Case = { set: Partial<Filters>; address: string; inLens?: false };
	const lists = Object.fromEntries(
		ID_LISTS.map((list): [IdList, Case] => [
			list,
			{ set: { [list]: ['x1'] } as Partial<Filters>, address: `${FILTER_KINDS[list].param}=x1` }
		])
	) as Record<IdList, Case>;
	const CASES = {
		...lists,
		without: { set: { without: ['contact'] }, address: 'without=contact' },
		inbox: { set: { inbox: false }, address: 'in_inbox=false' },
		resubmission: { set: { resubmission: true }, address: 'resubmission=true' },
		expired: { set: { expired: false }, address: 'expired=false' },
		hidden: { set: { hidden: 'true' }, address: 'hidden=true' },
		// A lens keeps the conditions as written, once read (`filter-conditions`, tested there).
		conditions: { set: { conditions: 'r1' }, address: 'conditions=r1', inLens: false },
		field: { set: { field: 'f1' }, address: 'field=f1' },
		fieldFrom: {
			set: { field: 'f1', fieldFrom: '2026-01-01' },
			address: 'field=f1&field_from=2026-01-01'
		},
		fieldTo: {
			set: { field: 'f1', fieldTo: '2026-12-31' },
			address: 'field=f1&field_to=2026-12-31'
		},
		dateFrom: { set: { dateFrom: '2026-01-01' }, address: 'date_from=2026-01-01' },
		dateTo: { set: { dateTo: '2026-12-31' }, address: 'date_to=2026-12-31' },
		period: { set: quickPick('last_year', today), address: 'period=last_year' },
		facts: {
			set: { facts: ['invoice_number:4711'] },
			address: 'fact=invoice_number:4711'
		}
	} satisfies Record<keyof Filters, Case>;

	it.each(Object.entries(CASES) as [keyof Filters, Case][])(
		'carries %s: read, written, narrowing, sent and kept in a lens',
		(_, { set, address, inLens }) => {
			const filters: Filters = { ...NO_FILTERS, ...set };
			expect(parseFilters(new URLSearchParams(address), today)).toEqual(filters);
			expect(writeFilters(new URLSearchParams(), filters).toString()).toBe(
				new URLSearchParams(address).toString()
			);
			expect(isFiltered(filters)).toBe(true);
			expect(apiQuery(filters)).not.toEqual(apiQuery(NO_FILTERS));
			if (inLens !== false) expect(filtersOf(lensFilter(filters), today)).toEqual(filters);
		}
	);

	it('lists no value of the filters twice and none that is gone', () => {
		expect(Object.keys(CASES).toSorted()).toEqual(Object.keys(NO_FILTERS).toSorted());
	});

	it('takes the hidden ones as left out, chosen or either, each through the address', () => {
		for (const hidden of ['true', 'any'] as const) {
			const filters = parseFilters(new URLSearchParams(`hidden=${hidden}`));
			expect(filters.hidden).toBe(hidden);
			expect(writeFilters(new URLSearchParams(), filters).get('hidden')).toBe(hidden);
			expect(apiQuery(filters).hidden).toBe(hidden);
		}
		expect(parseFilters(new URLSearchParams('hidden=false')).hidden).toBe('false');
	});
});

describe('the period of the document date', () => {
	it('is a whole year, a whole month or a span', () => {
		expect(yearPeriod(2026)).toEqual({ dateFrom: '2026-01-01', dateTo: '2026-12-31' });
		expect(yearPeriod(26)).toEqual({ dateFrom: '0026-01-01', dateTo: '0026-12-31' });
		expect(monthPeriod('2026-02')).toEqual({ dateFrom: '2026-02-01', dateTo: '2026-02-28' });
		expect(monthPeriod('2024-02').dateTo).toBe('2024-02-29');
		expect(periodOf(yearPeriod(2026))).toEqual({ kind: 'year', year: 2026 });
		expect(periodOf(monthPeriod('2026-09'))).toEqual({ kind: 'month', month: '2026-09' });
		expect(periodOf({ dateFrom: '2026-09-02', dateTo: null })).toEqual({
			kind: 'span',
			from: '2026-09-02',
			to: null
		});
		expect(periodOf({ dateFrom: null, dateTo: null })).toBeNull();
	});

	it('recognises whole years from one to a later one, for the bar and the chip alike', () => {
		const years = { dateFrom: '2017-01-01', dateTo: '2026-12-31' };
		expect(periodOf(years)).toEqual({ kind: 'years', from: 2017, to: 2026 });
		expect(periodLabel(years)).toBe(m.period_span({ from: '2017', to: '2026' }));
		// A day short of the whole years, or the years the wrong way round: days.
		expect(periodOf({ ...years, dateFrom: '2017-01-02' })).toMatchObject({ kind: 'span' });
		expect(periodOf({ dateFrom: '2026-01-01', dateTo: '2017-12-31' })).toMatchObject({
			kind: 'span'
		});
	});

	it('reads "from" with a first day alone, and up to with a last one', () => {
		expect(periodLabel({ dateFrom: '2026-09-02', dateTo: null })).toBe(
			m.period_from({ date: formatDate('2026-09-02') })
		);
		expect(periodLabel({ dateFrom: null, dateTo: '2026-09-20' })).toBe(
			m.period_to({ date: formatDate('2026-09-20') })
		);
	});
});

describe('the chip of a value', () => {
	it('brings the icon of a document type, none for a type without one', () => {
		const lookup = lookupOf({ documentTypes: [{ id: 'k1', icon: 'receipt' }, { id: 'k2' }] });
		const chips = filterChips({ ...NO_FILTERS, types: ['k1', 'k2'] }, lookup);
		expect(chips.map((chip) => chip.icon)).toEqual(['receipt', null]);
	});

	it('lets its fact go, the others stay', () => {
		const [chip] = filterChips({ ...NO_FILTERS, facts: ['iban', 'invoice_number'] }, NO_LOOKUP);
		expect(chip.without).toEqual({ facts: ['invoice_number'] });
	});

	it('says that the conditions are on their way, then that they cannot be read', async () => {
		const late = held();
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/conditions/late': late.route }));
		const name = () => filterChips({ ...NO_FILTERS, conditions: 'late' }, NO_LOOKUP)[0].name;
		expect(name()).toBe(m.filter_conditions_loading());
		await waitFor(() => expect(late.asked).toBe(1));
		late.answer(problem(422));
		await waitFor(() => expect(name()).toBe(m.filter_conditions_unknown()));
	});

	it('names a lens in the conditions, and says so of one that is gone, never its id', async () => {
		const inLens = (value: string) => ({ field: 'lens' as const, op: 'is' as const, value });
		await knowConditions('lenses', { all: [inLens('l1'), inLens('l2')], not: false });
		const chips = filterChips({ ...NO_FILTERS, conditions: 'lenses' }, NO_LOOKUP, [
			{ id: 'l1', name: 'Erledigt' }
		]);
		expect(chips.map((chip) => chip.name)).toEqual([
			m.filter_lens_in({ name: 'Erledigt' }),
			m.filter_lens_in({ name: m.filter_lens_unknown() })
		]);
	});
});

describe('a value chosen, left out or neither', () => {
	it('moves on with each tap: chosen, left out, neither', () => {
		let filters: Filters = NO_FILTERS;
		const tap = () => (filters = { ...filters, ...stepped(filters, 'tags', 't1') });
		expect(stateOf(filters, 'tags', 't1')).toBeNull();
		tap();
		expect(filters).toEqual({ ...NO_FILTERS, tags: ['t1'] });
		expect(stateOf(filters, 'tags', 't1')).toBe('on');
		tap();
		expect(filters).toEqual({ ...NO_FILTERS, notTags: ['t1'] });
		expect(stateOf(filters, 'tags', 't1')).toBe('not');
		tap();
		expect(filters).toEqual(NO_FILTERS);
	});

	it('carries the states of the row "Status" through the address, the API and a lens', () => {
		const filters = parseFilters(
			new URLSearchParams('resubmission=true&expired=false&hidden=any&in_inbox=bogus')
		);
		expect(filters).toEqual({ ...NO_FILTERS, resubmission: true, expired: false, hidden: 'any' });
		expect(isFiltered(filters)).toBe(true);
		const out = writeFilters(new URLSearchParams(), filters);
		expect(out.toString()).toBe('resubmission=true&expired=false&hidden=any');
		expect(apiQuery(filters)).toMatchObject({ resubmission: true, expired: false, hidden: 'any' });
		expect(lensFilter(filters)).toMatchObject({
			resubmission: true,
			expired: false,
			hidden: 'any'
		});
		expect(filtersOf(lensFilter(filters), '2026-09-15')).toEqual(filters);
		expect(cleared(filters, 'status')).toEqual(NO_FILTERS);
		// The hidden ones are left out by default: no parameter, nothing sent, nothing narrowed.
		expect(parseFilters(new URLSearchParams('hidden=bogus')).hidden).toBe('false');
		expect(writeFilters(new URLSearchParams(), NO_FILTERS).has('hidden')).toBe(false);
		expect(apiQuery(NO_FILTERS)).not.toHaveProperty('hidden', 'false');
		expect(isFiltered(NO_FILTERS)).toBe(false);
		expect(lensFilter(NO_FILTERS).hidden).toBe('false');
	});

	it('shows the hidden ones as a chip only when they are not left out', () => {
		const chips = (hidden: Filters['hidden']) =>
			filterChips({ ...NO_FILTERS, hidden }, NO_LOOKUP).map((chip) => [chip.state, chip.name]);
		expect(chips('false')).toEqual([]);
		expect(chips('true')).toEqual([['on', m.status_hidden()]]);
		expect(chips('any')).toEqual([['on', m.filter_hidden_too()]]);
		const [chip] = filterChips({ ...NO_FILTERS, hidden: 'any' }, NO_LOOKUP);
		expect(chip.without).toEqual({ hidden: 'false' });
	});

	it('takes the documents without a kind too, and no longer, each kind once', () => {
		const once = withWithout(withWithout(NO_FILTERS, 'topic', true), 'topic', true);
		expect(once.without).toEqual(['topic']);
		expect(withWithout(once, 'topic', false)).toEqual(NO_FILTERS);
	});

	it('lets go of a row with those left out and "ohne", the other rows stay', () => {
		const filters: Filters = {
			...NO_FILTERS,
			contacts: ['c1'],
			notContactGroups: ['g1'],
			notTags: ['t1'],
			without: ['contact', 'tags'],
			inbox: true
		};
		expect(cleared(filters, 'contact')).toEqual({
			...NO_FILTERS,
			notTags: ['t1'],
			without: ['tags'],
			inbox: true
		});
		expect(cleared(filters, 'status')).toEqual({ ...filters, inbox: null });
	});

	it('shows each as its chip in the order of the rows, left out and "ohne" marked', () => {
		const filters: Filters = {
			...NO_FILTERS,
			notContacts: ['c2'],
			contacts: ['c1'],
			without: ['contact'],
			notTags: ['t1'],
			inbox: false
		};
		expect(
			filterChips(filters, NO_LOOKUP).map((chip) => [chip.kind, chip.state, chip.name, chip.label])
		).toEqual([
			['contact', 'on', 'c1', m.filter_remove({ name: 'c1' })],
			['contact', 'not', 'c2', m.filter_not_remove({ name: 'c2' })],
			[
				'contact',
				'none',
				m.filter_without_contact(),
				m.filter_remove({ name: m.filter_without_contact() })
			],
			['tags', 'not', 't1', m.filter_not_remove({ name: 't1' })],
			['status', 'not', m.in_inbox(), m.filter_not_remove({ name: m.in_inbox() })]
		]);
		const states = filterChips({ ...NO_FILTERS, resubmission: true, expired: false }, NO_LOOKUP);
		expect(states.map((chip) => [chip.kind, chip.state, chip.name])).toEqual([
			['status', 'on', m.status_resubmission()],
			['status', 'not', m.status_expired()]
		]);
	});
});
