import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { components } from '#lib/api/schema.ts';
import { apiQuery, NO_FILTERS } from '#lib/filters.ts';
import { formatDate, formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, held, inTurn, problem } from '#lib/testing/api.ts';
import StreamView from './StreamView.svelte';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { settled, fixedDate, FAR_EAST } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

type StreamDocument = components['schemas']['StreamDocumentOut'];

/** A document that stands on `date`: without a date of its own and received on another day, so
 * only the day the API names (`day`) puts it there. */
const doc = (id: string, date: string, lane: StreamDocument['lane'] = 'green'): StreamDocument => ({
	id,
	title: `Abschlag ${id}`,
	document_date: null,
	created_at: '2020-01-15T10:00:00Z',
	day: date,
	contact_id: 'c1',
	document_type_id: 't1',
	lane
});

const series = (documents: StreamDocument[], changes: object = {}) => ({
	kind: 'series',
	documents,
	contact_id: 'c1',
	document_type_id: 't1',
	number: { kind: 'contract_number', value: 'V-1' },
	target: null,
	expected: null,
	parent: null,
	joins: null,
	folded: false,
	...changes
});

describe('StreamView', () => {
	beforeEach(() => goTo('/ui/documents'));

	it('shows the lanes on the months with the target and the expected document', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/stream': () => ({
				lanes: [
					series([doc('a', '2026-07-15'), doc('b', '2026-08-15')], {
						target: doc('v', '2026-06-01'),
						expected: {
							next_date: '2026-09-15',
							next_period: null,
							state: 'overdue',
							cadence: 'monthly',
							spread_days: 2
						}
					})
				],
				truncated: true
			})
		});
		vi.stubGlobal('fetch', api);
		const query = { ...apiQuery({ ...NO_FILTERS, contacts: ['c1'] }) };
		render(StreamView, { props: { query, lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		expect(within(table).getAllByRole('columnheader')).toHaveLength(5); // lanes + 4 months
		expect(within(table).getByRole('link', { name: /Abschlag v/ })).toBeTruthy();
		const day = formatDate('2026-07-15', { day: '2-digit', month: '2-digit' });
		expect(within(table).getByRole('link', { name: /Abschlag a/ }).textContent).toContain(day);
		expect(within(table).getByText(/V-1/)).toBeTruthy();
		// Overdue by a word, not by its colour alone.
		expect(within(table).getByText(m.expected_overdue())).toBeTruthy();
		const expected = m.stream_expected({ date: formatDate('2026-09-15') });
		expect(within(table).getByText(expected)).toBeTruthy();
		expect(screen.getByText(m.stream_truncated())).toBeTruthy();
		expect(calls(api)).toContain('GET /api/v1/documents/stream?contact_id=c1');
	});

	it('opens at the month of the server’s day, not of the browser’s', async () => {
		// 11:00 UTC on 31 December: already January on Kiritimati, still December on the server
		// (Berlin).
		fixedDate('2026-12-31T11:00:00Z', FAR_EAST);
		// The right edge of a month column, as a layout would give it.
		const rights: Record<string, number> = { '2026-11': 100, '2026-12': 200, '2027-01': 300 };
		const rect = vi.spyOn(Element.prototype, 'getBoundingClientRect');
		onTestFinished(() => rect.mockRestore());
		rect.mockImplementation(function (this: Element) {
			const month = (this as HTMLElement).dataset?.month;
			return new DOMRect(0, 0, month ? rights[month] : 0, 0);
		});
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': () => ({
					lanes: [
						series([doc('a', '2026-11-15')], {
							expected: {
								next_date: '2027-01-15',
								next_period: null,
								state: 'soon',
								cadence: 'monthly',
								spread_days: 2
							}
						})
					],
					truncated: false
				})
			})
		);
		render(StreamView, { props: { query: apiQuery(NO_FILTERS), lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		const scroller = table.closest('[data-stream-scroller]')!;
		await waitFor(() => expect(scroller.scrollLeft).toBe(200));
	});

	it('folds a stretch without documents and marks a document in processing', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': () => ({
					lanes: [
						series([doc('a', '2026-07-15'), doc('p', '2026-08-15', null)], {
							target: doc('v', '2021-06-01')
						})
					],
					truncated: false
				})
			})
		);
		render(StreamView, { props: { query: apiQuery(NO_FILTERS), lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		const gap = m.stream_gap({ count: formatNumber(60) }); // 2021-07 to 2026-06
		expect(within(table).getByRole('columnheader', { name: gap })).toBeTruthy();
		expect(within(table).getAllByRole('columnheader')).toHaveLength(5); // lanes, 06/21, gap, 07, 08
		expect(within(table).getByRole('link', { name: /Abschlag v/ })).toBeTruthy();
		expect(within(table).getByText(new RegExp(m.inbox_processing()))).toBeTruthy();
	});

	it('shows the lanes beyond the limit on demand', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': () => ({
					lanes: [
						series([doc('a', '2026-07-15'), doc('b', '2026-08-15')]),
						series([doc('c', '2026-07-16'), doc('d', '2026-08-16')], { folded: true }),
						{
							...series([doc('e', '2026-08-20')]),
							kind: 'branch',
							parent: 1,
							joins: 'd',
							folded: true
						},
						{ ...series([doc('s', '2026-05-01')]), kind: 'single', number: null }
					],
					truncated: false
				})
			})
		);
		render(StreamView, { props: { query: apiQuery(NO_FILTERS), lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		expect(within(table).queryByRole('link', { name: /Abschlag c/ })).toBeNull();
		expect(within(table).getByRole('link', { name: /Abschlag s/ })).toBeTruthy();
		const more = within(table).getByRole('button', {
			name: m.stream_more({ count: formatNumber(2) })
		});
		expect(more.getAttribute('aria-expanded')).toBe('false');
		// A `Button` of the row's size, with its hit area on a phone.
		expect(more.getAttribute('data-slot')).toBe('button');
		expect(more.className.split(' ')).toContain('h-8');
		await fireEvent.click(more);
		expect(within(table).getByRole('link', { name: /Abschlag c/ })).toBeTruthy();
		expect(within(table).getByRole('link', { name: /Abschlag e/ })).toBeTruthy();
		// What the branch refers to is read in its row, not only on hover.
		const branch = within(table)
			.getAllByRole('rowheader')
			.find((head) => head.textContent?.includes(m.stream_joins({ title: 'Abschlag d' })));
		expect(branch).toBeTruthy();
		expect(within(table).getByRole('button', { name: m.stream_fewer() })).toBeTruthy();
	});

	it('stays where one looks when the stream is read again', async () => {
		// Every event of any document reads the stream anew: the lanes folded again and the
		// months jumped back to the newest.
		const lanes = [
			series([doc('a', '2026-07-15'), doc('b', '2026-08-15')]),
			series([doc('c', '2026-07-16'), doc('d', '2026-08-16')], { folded: true })
		];
		const api = fakeApi({
			'GET /api/v1/documents/stream': () => ({ lanes, truncated: false })
		});
		vi.stubGlobal('fetch', api);
		const query = apiQuery(NO_FILTERS);
		const { rerender } = render(StreamView, { props: { query, lookup: null, version: 0 } });
		const table = () => screen.getByRole('table', { name: m.stream_lanes() });
		await screen.findByRole('table', { name: m.stream_lanes() });
		await fireEvent.click(within(table()).getByRole('button', { name: m.stream_more_one() }));
		const scroller = table().closest('[data-stream-scroller]')!;
		scroller.scrollLeft = 120;

		await rerender({ query, lookup: null, version: 1 });
		await waitFor(() => expect(calls(api)).toHaveLength(2));
		await settled();
		expect(within(table()).getByRole('link', { name: /Abschlag c/ })).toBeTruthy();
		expect(within(table()).getByRole('button', { name: m.stream_fewer() })).toBeTruthy();
		expect(scroller.scrollLeft).toBe(120);

		// Other filters: a new stream, opened at its newest month, the lanes folded.
		await rerender({
			query: apiQuery({ ...NO_FILTERS, contacts: ['c1'] }),
			lookup: null,
			version: 1
		});
		await waitFor(() => expect(calls(api)).toHaveLength(3));
		await waitFor(() =>
			expect(within(table()).queryByRole('link', { name: /Abschlag c/ })).toBeNull()
		);
		expect(scroller.scrollLeft).toBe(0);
	});

	it('says of a branch which document it joins, also the one its lane leads to', async () => {
		const main = series([doc('a', '2026-07-15')], { target: doc('v', '2026-06-01') });
		const branch = (id: string, joins: string) =>
			series([doc(id, '2026-07-16')], { kind: 'branch', parent: 0, joins });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': () => ({
					lanes: [main, branch('b', 'a'), branch('c', 'v')],
					truncated: false
				})
			})
		);
		render(StreamView, { props: { query: apiQuery(NO_FILTERS), lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		for (const title of ['Abschlag a', 'Abschlag v']) {
			expect(within(table).getByText(m.stream_joins({ title }), { exact: false })).toBeTruthy();
		}
	});

	it('keeps the lanes of the filters set last when the ones before come late', async () => {
		const slow = held();
		const api = fakeApi({ 'GET /api/v1/documents/stream': slow.route });
		vi.stubGlobal('fetch', api);
		const props = { query: apiQuery(NO_FILTERS), lookup: null };
		const { rerender } = render(StreamView, { props });
		await rerender({ ...props, query: apiQuery({ ...NO_FILTERS, contacts: ['c1'] }) });
		await waitFor(() => expect(slow.asked).toBe(2));
		const stream = (id: string) => ({ lanes: [series([doc(id, '2026-07-15')])], truncated: false });
		slow.answer(stream('new'), 1);
		expect(await screen.findByRole('link', { name: /Abschlag new/ })).toBeTruthy();
		slow.answer(stream('old'), 0);
		await settled(api);
		expect(screen.queryByRole('link', { name: /Abschlag old/ })).toBeNull();
		expect(screen.getByRole('link', { name: /Abschlag new/ })).toBeTruthy();
	});

	it('keeps the lanes one looks at, the problem above, when they cannot be read anew', async () => {
		const stream = { lanes: [series([doc('a', '2026-07-15')])], truncated: false };
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': inTurn(
					() => stream,
					() => problem(500)
				)
			})
		);
		const query = apiQuery(NO_FILTERS);
		const { rerender } = render(StreamView, { props: { query, lookup: null, version: 0 } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		await rerender({ query, lookup: null, version: 1 });
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(table.isConnected).toBe(true);
	});

	it('shows a chip in the Beam, paging through its lane: a chip is a small card', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/stream': () => ({
					lanes: [
						series([doc('a', '2026-07-15'), doc('b', '2026-08-15')], {
							target: doc('v', '2026-06-01')
						})
					],
					truncated: false
				})
			})
		);
		render(StreamView, { props: { query: apiQuery(NO_FILTERS), lookup: null } });
		const table = await screen.findByRole('table', { name: m.stream_lanes() });
		const chip = within(table).getByRole('link', { name: /Abschlag b/ });
		expect(chip.getAttribute('aria-haspopup')).toBe('dialog');
		chip.focus();
		await userEvent.keyboard('{Enter}');
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			shallow: true,
			state: { beam: { ids: ['a', 'b', 'v'], index: 1 } }
		});
	});
});
