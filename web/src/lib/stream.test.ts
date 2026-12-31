import { describe, expect, it } from 'vitest';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { laneOf, streamDocumentOf } from '#lib/testing/documents.ts';
import {
	axisOf,
	inMonth,
	laneTitle,
	openingMonth,
	type StreamLane,
	type StreamOut
} from './stream.ts';

const doc = (id: string, date: string, type: string | null = 't1') =>
	streamDocumentOf(id, date, { document_type_id: type });

const lane = ({ documents, ...changes }: Partial<StreamLane>) => laneOf(documents, changes);

const stream = (lanes: StreamLane[]): StreamOut => ({ lanes, truncated: false });

const lookup = {
	contacts: [{ id: 'c1', name: 'Stadtwerke' }],
	documentTypes: [
		{ id: 't1', name: 'Abschlag' },
		{ id: 't2', name: 'Reklamation' }
	]
} as never;

describe('the stream', () => {
	it('puts a document without a date on the day the server sorts it by', () => {
		// Half past eleven at night by UTC: October already in the time zone of the server.
		const late = {
			...doc('n', '2026-10-01'),
			document_date: null,
			created_at: '2026-09-30T23:30:00Z'
		};
		expect(inMonth(lane({ documents: [late] }), '2026-10')).toEqual([late]);
		expect(inMonth(lane({ documents: [late] }), '2026-09')).toEqual([]);
	});

	it('lays the months from the oldest to the expected one', () => {
		const found = stream([
			lane({
				documents: [doc('a', '2026-07-15'), doc('b', '2026-09-15')],
				target: doc('v', '2026-06-01'),
				expected: {
					next_date: '2026-10-15',
					next_period: null,
					state: 'soon',
					cadence: 'monthly',
					spread_days: 2
				}
			})
		]);
		expect(axisOf(found)).toEqual([
			{ kind: 'month', month: '2026-06' },
			{ kind: 'month', month: '2026-07' },
			{ kind: 'month', month: '2026-08' },
			{ kind: 'month', month: '2026-09' },
			{ kind: 'month', month: '2026-10' }
		]);
		expect(inMonth(found.lanes[0], '2026-09').map((item) => item.id)).toEqual(['b']);
	});

	it('folds a long stretch without documents into one gap, so an old contract stays in sight', () => {
		const found = stream([
			lane({
				documents: [doc('a', '2026-07-15'), doc('b', '2026-09-15')],
				target: doc('v', '2021-06-01')
			}),
			lane({ kind: 'single', documents: [doc('x', '2026-04-02')] })
		]);
		expect(axisOf(found)).toEqual([
			{ kind: 'month', month: '2021-06' },
			{ kind: 'gap', months: 57, from: '2021-07', to: '2026-03' },
			{ kind: 'month', month: '2026-04' },
			{ kind: 'month', month: '2026-05' },
			{ kind: 'month', month: '2026-06' },
			{ kind: 'month', month: '2026-07' },
			{ kind: 'month', month: '2026-08' },
			{ kind: 'month', month: '2026-09' }
		]);
	});

	it('folds three months without documents, and leaves two as they are', () => {
		const kinds = (next: string) =>
			axisOf(stream([lane({ documents: [doc('a', '2026-01-15'), doc('b', next)] })])).map(
				(column) => (column.kind === 'gap' ? column.months : column.month)
			);
		expect(kinds('2026-05-15')).toEqual(['2026-01', 3, '2026-05']);
		expect(kinds('2026-04-15')).toEqual(['2026-01', '2026-02', '2026-03', '2026-04']);
	});

	it('names a series by contact and type, a branch by its first type and month, the rest Einzeln', () => {
		expect(laneTitle(lane({}), lookup)).toBe('Stadtwerke · Abschlag');
		const month = formatDate('2026-08-01', { month: 'short', year: '2-digit' });
		const branch = lane({ kind: 'branch', documents: [doc('r', '2026-08-01', 't2')] });
		expect(laneTitle(branch, lookup)).toBe(`Reklamation · ${month}`);
		const untyped = lane({ kind: 'chain', documents: [doc('Mahnung', '2026-08-20', null)] });
		expect(laneTitle(untyped, lookup)).toBe(`Mahnung · ${month}`);
		expect(laneTitle(lane({ kind: 'single' }), lookup)).toBe(m.stream_single());
	});

	it('names a series by its first document or number while the names are not at hand', () => {
		expect(
			laneTitle(
				lane({
					number: { kind: 'contract_number', value: 'V-1' },
					documents: [doc('a', '2026-07-15')]
				}),
				null
			)
		).toBe('a');
		expect(laneTitle(lane({ number: { kind: 'contract_number', value: 'V-1' } }), null)).toBe(
			'V-1'
		);
	});

	it('opens at the newest document or today, not at an expected date far ahead', () => {
		const found = stream([
			lane({
				documents: [doc('a', '2025-01-15'), doc('b', '2026-01-15')],
				expected: {
					next_date: '2027-01-15',
					next_period: null,
					state: 'later',
					cadence: 'yearly',
					spread_days: 2
				}
			})
		]);
		const axis = axisOf(found); // 2025-01, gap, 2026-01, gap, 2027-01
		expect(openingMonth(found, axis, '2026-01-20')).toBe('2026-01');
		// Today lies in the gap before the expected month: the last month column before it.
		expect(openingMonth(found, axis, '2026-10-26')).toBe('2026-01');
		expect(openingMonth(found, axis, '2025-06-01')).toBe('2026-01');
		expect(openingMonth(stream([]), [], '2026-10-26')).toBeNull();
		// A target alone, as the documents of its lane lie outside the filter.
		const target = stream([lane({ target: doc('v', '2026-03-01') })]);
		expect(openingMonth(target, axisOf(target), '2025-06-01')).toBe('2026-03');
	});
});
