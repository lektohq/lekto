// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { describe, expect, it } from 'vitest';
import { baseOf, reachedDay, sampleQuery } from './dates.ts';
import { newDate, type DateNode } from './model.ts';

function date(changes: Partial<DateNode>): DateNode {
	return { ...newDate(), ...changes };
}

describe('the day a date rule reaches', () => {
	it('shifts first, then goes to the end of the period, as the backend counts', () => {
		const cases: [string, Partial<DateNode>, string][] = [
			['2026-03-15', { direction: 'after', count: 10, unit: 'years', endOf: 'year' }, '2036-12-31'],
			['2026-03-15', { direction: 'after', count: 14, unit: 'days' }, '2026-03-29'],
			['2026-03-15', { direction: 'on', endOf: 'quarter' }, '2026-03-31'],
			['2026-01-31', { direction: 'after', count: 1, unit: 'months' }, '2026-02-28'],
			[
				'2026-12-31',
				{ direction: 'before', count: 3, unit: 'months', endOf: 'month' },
				'2026-09-30'
			],
			['2026-02-28', { direction: 'after', count: 1, unit: 'months' }, '2026-03-31'],
			['2027-03-31', { direction: 'before', count: 14, unit: 'days' }, '2027-03-17'],
			['2027-03-31', { direction: 'before', count: 2, unit: 'weeks' }, '2027-03-17'],
			['2026-11-15', { direction: 'on', endOf: 'quarter' }, '2026-12-31']
		];
		for (const [base, changes, reached] of cases) {
			expect(reachedDay(base, date(changes)), `${base} ${JSON.stringify(changes)}`).toBe(reached);
		}
		expect(reachedDay('none', date({}))).toBeNull();
	});

	it('reads the base date of a document', () => {
		const document = {
			document_date: '2026-03-15',
			created_at: '2026-03-16T09:00:00Z',
			fields: { due: '2027-03-31', term: { start: '2026-04-01', end: '2028-03-31' } }
		};
		expect(baseOf(document, date({ base: 'document_date' }))).toBe('2026-03-15');
		expect(baseOf(document, date({ base: 'added' }))).toBe('2026-03-16');
		expect(baseOf(document, date({ base: 'field', fieldId: 'due' }))).toBe('2027-03-31');
		expect(baseOf(document, date({ base: 'field', fieldId: 'term', bound: 'end' }))).toBe(
			'2028-03-31'
		);
		expect(baseOf(document, date({ base: 'field', fieldId: 'term', bound: 'start' }))).toBe(
			'2026-04-01'
		);
		expect(baseOf(document, date({ base: 'field', fieldId: 'other' }))).toBeNull();
	});

	it('looks for the next document whose date comes, in the rule s space', () => {
		expect(sampleQuery(date({ base: 'field', fieldId: 'due' }), '2026-12-13', 's1')).toEqual({
			space_id: ['s1'],
			limit: 1,
			sort: 'field',
			sort_field_id: 'due',
			field_id: 'due',
			field_from: '2026-12-13'
		});
		expect(sampleQuery(date({ base: 'document_date' }), '2026-12-13', null)).toEqual({
			limit: 1,
			sort: 'document_date',
			document_date_from: '2026-12-13'
		});
		expect(sampleQuery(date({ base: 'added' }), '2026-12-13', null)).toEqual({
			limit: 1,
			sort: '-created_at'
		});
	});
});
