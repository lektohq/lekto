import { describe, expect, it, vi } from 'vitest';
import {
	isIsoDay,
	isoDayIn,
	isoDayLocal,
	isoDayUtc,
	isoYear,
	DAY_MS,
	daysBetween,
	lastDayOfMonth,
	nextMonth,
	localDay,
	pad2,
	readIsoDay,
	utcDay,
	utcTime
} from './dates.ts';

describe('days', () => {
	it('recognises a day', () => {
		expect(isIsoDay('2026-10-01')).toBe(true);
		expect(isIsoDay('2026-10-01T00:00:00Z')).toBe(false);
		expect(isIsoDay('2026-10')).toBe(false);
	});

	it.each([
		['2026-03-15', '2026-03-15'],
		['20260315', '2026-03-15'],
		['2026-W01', '2025-12-29'],
		['2026-W53-7', '2027-01-03'],
		['2021W011', '2021-01-04'],
		['2026-02-30', null],
		['2026-W54', null],
		['15.03.2026', null],
		['', null]
	])('reads the day of %o', (text, day) => {
		// Which spellings the API takes: `rules/check-cases.json`.
		expect(readIsoDay(text)).toBe(day);
	});

	it('pads to two digits', () => {
		expect(pad2(7)).toBe('07');
		expect(pad2(12)).toBe('12');
	});

	it('keeps the calendar day west of Greenwich', () => {
		vi.stubEnv('TZ', 'America/New_York');
		const day = localDay('2026-10-01');
		expect([day.getFullYear(), day.getMonth(), day.getDate()]).toEqual([2026, 9, 1]);
		expect(isoDayLocal(day)).toBe('2026-10-01');
	});

	it('keeps a year below 100, which `Date` takes for one of the last century', () => {
		expect(isoDayLocal(localDay('0026-03-31'))).toBe('0026-03-31');
		expect(localDay('0026-03-31').getFullYear()).toBe(26);
		expect(isoDayUtc(utcDay('0026-03-31'))).toBe('0026-03-31');
		expect(isoDayUtc(utcTime(26, 14, 1))).toBe('0027-02-01');
		expect(lastDayOfMonth(4, 2)).toBe(29); // 1904 was a leap year, 1900 was none
		expect(lastDayOfMonth(0, 2)).toBe(29);
		expect(nextMonth('0099-12')).toBe('0100-01');
		expect(isoYear(26)).toBe('0026');
	});

	it('reads and writes a day in UTC', () => {
		expect(utcDay('2026-10-01').toISOString()).toBe('2026-10-01T00:00:00.000Z');
		expect(isoDayUtc(Date.UTC(2026, 9, 1, 23))).toBe('2026-10-01');
	});

	it('writes the day of a moment in a time zone, whatever the browser’s', () => {
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		const moment = new Date('2026-12-31T23:30:00Z');
		expect(isoDayIn(moment, 'Europe/Berlin')).toBe('2027-01-01');
		expect(isoDayIn(moment, 'UTC')).toBe('2026-12-31');
		expect(isoDayIn(moment, 'America/New_York')).toBe('2026-12-31');
	});

	it('knows the last day of a month', () => {
		expect(lastDayOfMonth(2026, 2)).toBe(28);
		expect(lastDayOfMonth(2028, 2)).toBe(29);
		expect(lastDayOfMonth(2026, 12)).toBe(31);
	});

	it('steps to the next month, over the end of a year', () => {
		expect(nextMonth('2026-02')).toBe('2026-03');
		expect(nextMonth('2026-12')).toBe('2027-01');
	});

	it('counts the days between two moments, to the nearest', () => {
		expect(daysBetween(utcDay('2026-10-01'), utcDay('2026-11-01'))).toBe(31);
		expect(daysBetween(utcDay('2026-10-02'), utcDay('2026-10-01'))).toBe(-1);
		expect(daysBetween(0, 1.6 * DAY_MS)).toBe(2);
	});
});
