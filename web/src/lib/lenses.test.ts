import { waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { NO_FILTERS, parseFilters, quickPick, relativePeriod, yearPeriod } from './filters.ts';
import {
	lensDiffers,
	lensFilter,
	lensFilters,
	lensParams,
	lensReady,
	lensUnreadable,
	learnLensFacts,
	type Lens,
	lensCount
} from './lenses.ts';
import { forgetRefs, refValue } from './fact-refs.svelte.ts';
import { conditionsOfRef, forgetConditions } from './filter-conditions.svelte.ts';
import { knowConditions } from '#lib/testing/refs.ts';
import { factFilterLabel } from './facts.ts';
import { calls, fakeApi, problem, noAnswer } from '#lib/testing/api.ts';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { lensOf, searchPageOf } from '#lib/testing/documents.ts';

const TODAY = '2026-10-20';

describe('periods that move with the day', () => {
	it('are this year, the last twelve months up to today and last year', () => {
		expect(relativePeriod('this_year', TODAY)).toEqual({
			dateFrom: '2026-01-01',
			dateTo: '2026-12-31'
		});
		expect(relativePeriod('last_12_months', TODAY)).toEqual({
			dateFrom: '2025-10-21',
			dateTo: null
		});
		expect(relativePeriod('last_year', TODAY)).toEqual({
			dateFrom: '2025-01-01',
			dateTo: '2025-12-31'
		});
	});

	// The cases of the core (`test_a_relative_period_as_the_web_ui_reckons_it`), one day of
	// documents apart on a leap day before.
	it.each([
		['this_year', '2026-11-01', '2026-01-01', '2026-12-31'],
		['last_year', '2026-01-01', '2025-01-01', '2025-12-31'],
		['last_12_months', '2026-11-01', '2025-11-02', null],
		['last_12_months', '2028-02-29', '2027-03-01', null],
		['last_12_months', '2028-02-28', '2027-03-01', null],
		['last_12_months', '2028-03-01', '2027-03-02', null]
	] as const)('%s as of %s is the core’s', (period, today, dateFrom, dateTo) => {
		expect(relativePeriod(period, today)).toEqual({ dateFrom, dateTo });
	});
});

describe('a lens in the URL', () => {
	it('opens with its filters and sort, a moving period by its name', () => {
		const opened = lensParams(
			lensOf({
				filter: { tag_ids: ['t1', 't2'], document_period: 'this_year', field_id: 'f2' },
				sort: '-field',
				sort_field_id: 'f1'
			}),
			TODAY
		);
		expect(opened.toString()).toBe(
			'lens=l1&tag=t1&tag=t2&field=f2&period=this_year&sort=-field&sort_field=f1'
		);
		// The page reads the days of today from it.
		expect(parseFilters(opened, TODAY)).toMatchObject({
			dateFrom: '2026-01-01',
			dateTo: '2026-12-31',
			period: 'this_year'
		});
		// Its words go into the history entry, never into the URL.
		const searched = lensParams(lensOf({ query: 'power bill', sort: 'relevance' }), TODAY);
		expect(searched.toString()).toBe('lens=l1&sort=relevance');
		expect(lensFilters(lensOf({ filter: { document_date_from: '2024-05-01' } }), TODAY)).toEqual({
			...NO_FILTERS,
			dateFrom: '2024-05-01'
		});
	});

	it('is saved from the filters, a quick pick as such', () => {
		const filters = { ...NO_FILTERS, contacts: ['c1'], ...quickPick('last_year', TODAY) };
		expect(lensFilter(filters)).toMatchObject({
			contact_ids: ['c1'],
			document_period: 'last_year',
			document_date_from: null,
			document_date_to: null
		});
		const fixed = { ...NO_FILTERS, dateFrom: '2024-01-01', dateTo: '2024-12-31' };
		expect(lensFilter(fixed)).toMatchObject({
			document_period: null,
			document_date_from: '2024-01-01',
			document_date_to: '2024-12-31'
		});
	});

	it("keeps the period of a field's value with its field", () => {
		const lens = lensOf({
			filter: { field_id: 'f1', field_from: '2026-07-01', field_to: '2026-09-30' }
		});
		const opened = lensParams(lens, TODAY);
		expect(opened.toString()).toBe('lens=l1&field=f1&field_from=2026-07-01&field_to=2026-09-30');
		expect(lensFilter(parseFilters(opened, TODAY))).toMatchObject({
			field_id: 'f1',
			field_from: '2026-07-01',
			field_to: '2026-09-30'
		});
		expect(lensDiffers(lens, opened, '', TODAY)).toBe(false);
	});

	it('keeps a year chosen as such, though it is last year today', () => {
		// The bar "2025" gives the days of "last year" in 2026; a lens of them must not show
		// 2026 from the first of January on.
		const year = { ...NO_FILTERS, ...yearPeriod(2025) };
		expect(lensFilter(year)).toMatchObject({
			document_period: null,
			document_date_from: '2025-01-01',
			document_date_to: '2025-12-31'
		});
		// And a lens kept so stays so when it is opened and saved again.
		const kept = lensOf({
			filter: { document_date_from: '2025-01-01', document_date_to: '2025-12-31' }
		});
		const opened = lensParams(kept, TODAY);
		expect(opened.toString()).toBe('lens=l1&date_from=2025-01-01&date_to=2025-12-31');
		expect(lensFilter(parseFilters(opened, TODAY)).document_period).toBeNull();
		expect(lensDiffers(kept, opened, '', TODAY)).toBe(false);
		// The quick pick of the same days is another choice.
		const moving = new URLSearchParams('lens=l1&period=last_year');
		expect(lensDiffers(kept, moving, '', TODAY)).toBe(true);
	});
});

describe('the facts of a lens', () => {
	it('go to the URL and come back as the lens keeps them', async () => {
		const kept = lensOf({
			filter: {
				facts: [
					{ kind: 'invoice_number', value: 'R1001', ref: 'Zm9v' },
					{ kind: 'order_number', value: null, ref: null }
				]
			}
		});
		const opened = lensParams(kept, TODAY);
		// The value by its reference, never as written.
		expect(opened.getAll('fact')).toEqual(['invoice_number:Zm9v', 'order_number']);
		expect(lensFilter(lensFilters(kept, TODAY)).facts).toEqual([
			{ kind: 'invoice_number', ref: 'Zm9v' },
			{ kind: 'order_number', ref: null }
		]);
		await learnLensFacts(Promise.resolve([kept]));
		expect(factFilterLabel('invoice_number:Zm9v')).toContain('R1001');
		// A kind this UI does not know (an old link) the lens does not keep.
		const old = lensFilters(kept, TODAY);
		expect(lensFilter({ ...old, facts: ['::refers', 'bogus'] }).facts).toEqual([]);
	});
});

describe('what lenses name by reference', () => {
	it('is not kept for the next person when they come after signing out', async () => {
		vi.stubGlobal('fetch', fakeApi({}, noAnswer));
		const kept = lensOf({
			filter: {
				facts: [{ kind: 'iban', ref: 'late', value: 'DE89370400440532013000' }],
				conditions: { all: [], not: false },
				conditions_ref: 'late'
			}
		});
		let answer: (lenses: Lens[]) => void = () => {};
		const learned = learnLensFacts(new Promise((resolve) => (answer = resolve)));
		forgetRefs();
		forgetConditions();
		answer([kept]);
		expect(await learned).toEqual([kept]);
		expect(refValue('iban', 'late')).toBeUndefined();
		expect(conditionsOfRef('late')).toBeUndefined();
	});
});

describe('a page and its lens', () => {
	it('differ in filters, words or sort, not in the order of repeated values', () => {
		const open = lensOf({ filter: { tag_ids: ['t1', 't2'] }, sort: 'title' });
		const same = new URLSearchParams('lens=l1&sort=title&tag=t2&tag=t1');
		expect(lensDiffers(open, same, '', TODAY)).toBe(false);
		expect(lensDiffers(open, same, 'power', TODAY)).toBe(true);
		expect(lensDiffers({ ...open, query: 'power' }, same, 'power', TODAY)).toBe(false);
		for (const other of [
			'lens=l1&sort=title&tag=t1',
			'lens=l1&sort=title&tag=t1&tag=t2&contact=c1',
			'lens=l1&tag=t1&tag=t2'
		]) {
			expect(lensDiffers(open, new URLSearchParams(other), '', TODAY)).toBe(true);
		}
		// A further page of the list is the same lens.
		expect(
			lensDiffers(open, new URLSearchParams('lens=l1&sort=title&tag=t2&tag=t1&page=2'), '', TODAY)
		).toBe(false);
		const moving = lensOf({ filter: { document_period: 'this_year' } });
		expect(lensDiffers(moving, new URLSearchParams('lens=l1&period=this_year'), '', TODAY)).toBe(
			false
		);
		// Its days of today chosen as such are a fixed year, another choice.
		expect(
			lensDiffers(
				moving,
				new URLSearchParams('lens=l1&date_from=2026-01-01&date_to=2026-12-31'),
				'',
				TODAY
			)
		).toBe(true);
	});
});

describe('the conditions and the status of a lens', () => {
	it('keep "ohne", the status and the conditions, these by their reference in the URL', async () => {
		const conditions = {
			all: [{ field: 'lens' as const, op: 'is_not' as const, value: 'l2' }],
			not: false
		};
		const lens = lensOf({
			filter: {
				not_tag_ids: ['t1'],
				without: ['topic'],
				in_inbox: true,
				conditions,
				conditions_ref: 'ref-1'
			}
		});
		await learnLensFacts(Promise.resolve([lens]));
		const params = lensParams(lens, TODAY);
		expect(params.getAll('not_tag')).toEqual(['t1']);
		expect(params.getAll('without')).toEqual(['topic']);
		expect(params.get('in_inbox')).toBe('true');
		// The reference, never the values.
		expect(params.get('conditions')).toBe('ref-1');
		expect(params.toString()).not.toContain('l2');
		const filters = parseFilters(params, TODAY);
		expect(lensReady(filters)).toBe(true);
		expect(lensFilter(filters)).toMatchObject({
			not_tag_ids: ['t1'],
			without: ['topic'],
			in_inbox: true,
			conditions
		});
	});

	it('waits for conditions the page does not know yet', async () => {
		// The page asks the API about them; its answer is still to come.
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/documents/conditions/ref-unknown': noAnswer }));
		const filters = { ...NO_FILTERS, conditions: 'ref-unknown' };
		await knowConditions('ref-known', { all: [], not: false });
		expect(lensReady({ ...NO_FILTERS, conditions: 'ref-known' })).toBe(true);
		expect(lensReady(NO_FILTERS)).toBe(true);
		expect(lensReady(filters)).toBe(false);
		// Asked about is not refused.
		expect(lensUnreadable(filters)).toBe(false);
	});

	it('keeps no conditions the API refused to read, and says so', async () => {
		// Another user's, damaged, or sealed with an older key: a lens would keep none of them.
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/documents/conditions/ref-refused': () => problem(422) })
		);
		const filters = { ...NO_FILTERS, conditions: 'ref-refused' };
		expect(lensReady(filters)).toBe(false); // asks the API
		await waitFor(() => expect(lensUnreadable(filters)).toBe(true));
		expect(lensReady(filters)).toBe(false);
		await knowConditions('ref-read', { all: [], not: false });
		expect(lensUnreadable({ ...NO_FILTERS, conditions: 'ref-read' })).toBe(false);
		expect(lensUnreadable(NO_FILTERS)).toBe(false);
	});
});

describe('how many documents of all users a lens shows', () => {
	it.each([
		['all documents', null],
		['a filter', lensOf({ id: 'l1' })]
	])('counts %s over all users', async (_, lens) => {
		const countOf = vi.fn().mockResolvedValue({ total: 7 });
		expect(await lensCount(lens, '2026-12-01', true, countOf)).toBe(7);
		expect(countOf).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ all_users: true }));
	});

	it('counts a search over all users', async () => {
		signIn('admin');
		const api = fakeApi({
			'POST /api/v1/documents/search': () => searchPageOf([], { estimated_total: 3 })
		});
		vi.stubGlobal('fetch', api);
		const lens = lensOf({ id: 'l1', query: 'Strom' });
		expect(await lensCount(lens, '2026-12-01', true, vi.fn())).toBe(3);
		expect(calls(api)[0]).toContain('all_users=true');
		session.clear();
	});
});
