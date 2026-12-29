import { describe, expect, it } from 'vitest';
import { isIsoDay } from './dates.ts';
import cases from './period-cases.json';
import { periodKind, readPeriod, writePeriod } from './periods.ts';

describe('periods', () => {
	it('are what their ends make them', () => {
		expect(periodKind('2026-09-15', '2026-09-15')).toBe('day');
		expect(periodKind('2026-09-14', '2026-09-20')).toBe('week');
		expect(periodKind('2026-09-15', '2026-09-21')).toBe('span'); // Tuesday to Monday
		expect(periodKind('2028-02-01', '2028-02-29')).toBe('month');
		expect(periodKind('2026-07-01', '2026-09-30')).toBe('quarter');
		expect(periodKind('2026-02-01', '2026-04-30')).toBe('span');
		expect(periodKind('2025-01-01', '2025-12-31')).toBe('year');
	});

	it('are written in ISO 8601, a quarter as 2026-Q3', () => {
		expect(writePeriod('2026-09-01', '2026-09-30')).toBe('2026-09');
		expect(writePeriod('2026-09-14', '2026-09-20')).toBe('2026-W38');
		expect(writePeriod('2026-12-28', '2027-01-03')).toBe('2026-W53');
		expect(writePeriod('2025-12-29', '2026-01-04')).toBe('2026-W01');
		expect(writePeriod('2026-07-01', '2026-09-30')).toBe('2026-Q3');
		expect(writePeriod('2025-01-01', '2025-12-31')).toBe('2025');
		expect(writePeriod('2026-09-15', '2026-09-15')).toBe('2026-09-15');
		expect(writePeriod('2026-09-01', '2026-09-14')).toBe('2026-09-01/2026-09-14');
		// Not (yet) a period.
		expect(writePeriod('2026-09-01', '')).toBe('');
		expect(writePeriod('2026-09-30', '2026-09-01')).toBe('');
	});

	it.each([
		['2026', '2026-01-01', '2026-12-31'],
		['2026-Q2', '2026-04-01', '2026-06-30'],
		['2026q4', '2026-10-01', '2026-12-31'],
		['2026-03', '2026-03-01', '2026-03-31'],
		['2028-02', '2028-02-01', '2028-02-29'],
		['2026-W17', '2026-04-20', '2026-04-26'],
		['2026-w1', '2025-12-29', '2026-01-04'],
		['2026-03-31', '2026-03-31', '2026-03-31'],
		['2026-03-01/2026-03-14', '2026-03-01', '2026-03-14'],
		['KW 17/2026', '2026-04-20', '2026-04-26'],
		['kw17 2026', '2026-04-20', '2026-04-26'],
		['Week 17, 2026', '2026-04-20', '2026-04-26'],
		['Q2 2026', '2026-04-01', '2026-06-30'],
		['Q2/2026', '2026-04-01', '2026-06-30'],
		['03/2026', '2026-03-01', '2026-03-31'],
		['3.2026', '2026-03-01', '2026-03-31'],
		['März 2026', '2026-03-01', '2026-03-31'],
		['Maerz 2026', '2026-03-01', '2026-03-31'],
		['Sept. 2026', '2026-09-01', '2026-09-30'],
		// The abbreviations that are no prefix of their month's name.
		['Mrz 2026', '2026-03-01', '2026-03-31'],
		['MRZ. 2026', '2026-03-01', '2026-03-31'],
		['Jän 2026', '2026-01-01', '2026-01-31'],
		['Jänner 2026', '2026-01-01', '2026-01-31'],
		['May 2026', '2026-05-01', '2026-05-31'],
		['31.03.2026', '2026-03-31', '2026-03-31'],
		['1.3.2026', '2026-03-01', '2026-03-01'],
		['01.03.2026–14.03.2026', '2026-03-01', '2026-03-14'],
		['01.03.2026 - 14.03.2026', '2026-03-01', '2026-03-14'],
		['1.3.2026 bis 14.3.2026', '2026-03-01', '2026-03-14'],
		['2026-03/2026-05', '2026-03-01', '2026-05-31'],
		['KW 17/2026 – KW 18/2026', '2026-04-20', '2026-05-03'],
		// A quarter to a quarter, or to a month where there is no such quarter.
		['Q1/2026 – 3/2026', '2026-01-01', '2026-09-30'],
		['Q1/2026 – 12/2026', '2026-01-01', '2026-12-31'],
		['Q4/2025 – 5/2026', '2025-10-01', '2026-05-31'],
		['2. Quartal 2026 bis 06/2026', '2026-04-01', '2026-06-30'],
		['  2026-Q2  ', '2026-04-01', '2026-06-30']
	])('reads %s', (text, start, end) => {
		expect(readPeriod(text)).toEqual({ start, end });
	});

	// Beside them what the core reads in a document (`backend/tests/unit/test_periods_web.py`).
	it.each(cases.read)('reads $text as the core does', ({ text, start, end }) => {
		expect(readPeriod(text)).toEqual({ start, end });
	});

	it.each(cases.none)('does not read %j, as the core does not', (text) => {
		expect(readPeriod(text)).toBeNull();
	});

	it.each([
		['1. September bis 5. Oktober 2026', '2026-09-01', '2026-10-05'],
		['September bis Oktober 2026', '2026-09-01', '2026-10-31'],
		['KW 17 – KW 18/2026', '2026-04-20', '2026-05-03'],
		['KW 50–KW 53/2026', '2026-12-07', '2027-01-03'],
		['Woche 10–12.2026', '2026-03-02', '2026-03-22'],
		['10. KW – 12/2026', '2026-03-02', '2026-03-22'],
		['1. Quartal – 3/2026', '2026-01-01', '2026-09-30'],
		// Months, and a day to the end of a month.
		['März–5/2026', '2026-03-01', '2026-05-31'],
		['15.03.–5/2026', '2026-03-15', '2026-05-31'],
		['Q1–Q2 2026', '2026-01-01', '2026-06-30'],
		// The start in the end's month stays in its year, also before a whole week or month.
		['15.05.–5/2026', '2026-05-15', '2026-05-31'],
		['08 – 10/2026', '2026-08-01', '2026-10-31'],
		// A start of another kind, before new year.
		['Q4 – März 2027', '2026-10-01', '2027-03-31'],
		['15.12. – KW 2/2027', '2026-12-15', '2027-01-17'],
		['Dezember bis 14.01.2027', '2026-12-01', '2027-01-14'],
		['Dez./Jan. 2027', '2026-12-01', '2027-01-31']
	])('reads %s, the year said once', (text, start, end) => {
		expect(readPeriod(text)).toEqual({ start, end });
	});

	it('keeps a year below 100 as it is written, and knows none the API has no days of', () => {
		expect(readPeriod('31.03.0026')).toEqual({ start: '0026-03-31', end: '0026-03-31' });
		expect(readPeriod('03/0026')).toEqual({ start: '0026-03-01', end: '0026-03-31' });
		expect(readPeriod('0026-Q2')).toEqual({ start: '0026-04-01', end: '0026-06-30' });
		expect(writePeriod('0050-01-03', '0050-01-09')).toBe('0050-W01');
		expect(readPeriod('0050-W01')).toEqual({ start: '0050-01-03', end: '0050-01-09' });
		expect(readPeriod('0000')).toBeNull();
		expect(readPeriod('9999')).toEqual({ start: '9999-01-01', end: '9999-12-31' });
		const last = readPeriod('9999-W52');
		expect(last === null || isIsoDay(last.end)).toBe(true);
	});

	it.each([
		'',
		'2026-13',
		'2026-Q5',
		'2027-W53', // 2027 has 52 weeks (2026 has 53)
		'31.02.2026',
		'2026-W00',
		'Ma 2026',
		'Montag 2026',
		'2026-03-14/2026-03-01',
		// The month of a year, no span to its end.
		'5-2026',
		'5 - 2026',
		'März-2026',
		'KW17-2026',
		// Days or months: the end does not say.
		'1.-9.2026',
		// A date to the core, and one of two days: no months.
		'08-10/2026',
		'08/10/2026',
		'28.-03.01.2027',
		'September 30-1, 2026',
		'5. bis 6. Quartal 2026',
		'KW 38/10/2026',
		'20.12./10/2026',
		// No quarter, and no month either.
		'Q1–5/2026',
		'Q1–12/2026',
		'1. Quartal – 12/2026',
		'3 - Oktober 2026',
		'irgendwann'
	])('does not read %j', (text) => {
		expect(readPeriod(text)).toBeNull();
	});

	it('reads the same day at both ends as that day', () => {
		expect(readPeriod('2026-03-14/2026-03-14')).toEqual({ start: '2026-03-14', end: '2026-03-14' });
	});

	it('reads what it writes', () => {
		for (const [start, end] of [
			['2026-09-01', '2026-09-30'],
			['2026-12-28', '2027-01-03'],
			['2026-07-01', '2026-09-30'],
			['2025-01-01', '2025-12-31'],
			['2026-09-15', '2026-09-15'],
			['2026-09-01', '2026-09-14']
		]) {
			expect(readPeriod(writePeriod(start, end))).toEqual({ start, end });
		}
	});
});
