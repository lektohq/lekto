import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { getLocale, overwriteSetLocale, setLocale } from '#lib/paraglide/runtime.js';
import {
	browserZone,
	changeLanguage,
	formatDate,
	formatDecimal,
	formatList,
	formatMoment,
	formatMoney,
	formatNumber,
	formatTime,
	listLocale,
	quoted,
	regionalLocale
} from './i18n.ts';

describe('regionalLocale', () => {
	it("takes the browser's region for the UI language", () => {
		expect(regionalLocale('en', ['de-DE', 'en-GB', 'en'])).toBe('en-GB');
		expect(regionalLocale('de', ['de-AT', 'en-US'])).toBe('de-AT');
		expect(regionalLocale('de', ['DE-ch'])).toBe('DE-ch');
	});

	it('falls back to Germany and the US', () => {
		expect(regionalLocale('de', ['en-GB', 'de'])).toBe('de-DE');
		expect(regionalLocale('en', [])).toBe('en-US');
	});

	it('does not take a language that merely starts alike', () => {
		expect(regionalLocale('de', ['dev-XX'])).toBe('de-DE');
	});
});

describe('changeLanguage', () => {
	it('chooses another language, and keeps no choice of the one shown already', () => {
		const own = setLocale;
		onTestFinished(() => overwriteSetLocale(own));
		const chosen = vi.fn();
		overwriteSetLocale(chosen);
		changeLanguage(getLocale());
		expect(chosen).not.toHaveBeenCalled();
		changeLanguage('de');
		expect(chosen).toHaveBeenCalledExactlyOnceWith('de');
	});
});

describe('formatDate', () => {
	it('keeps a day the same calendar day west of Greenwich', () => {
		vi.stubEnv('TZ', 'America/New_York');
		expect(formatDate('2026-10-01', { day: 'numeric', month: 'numeric', year: 'numeric' })).toBe(
			'10/1/2026'
		);
	});

	it('shows a moment in the browser time', () => {
		expect(formatDate('2026-10-01T23:30:00Z', { dateStyle: 'short', timeStyle: 'short' })).toBe(
			'10/2/26, 1:30 AM'
		);
	});

	it('returns text that is no date as it is', () => {
		expect(formatDate('yesterday')).toBe('yesterday');
		expect(formatDate(new Date(Number.NaN))).toBe('');
	});

	it('follows the device into another time zone', () => {
		const at = '2026-10-01T23:30:00Z';
		vi.stubEnv('TZ', 'Europe/Berlin');
		expect(formatMoment(at, 'short')).toBe('10/2/26, 1:30 AM');
		vi.stubEnv('TZ', 'America/New_York');
		expect(formatMoment(at, 'short')).toBe('10/1/26, 7:30 PM');
		// The same offset in winter, another in summer.
		vi.stubEnv('TZ', 'Africa/Algiers');
		expect(formatMoment(at, 'short')).toBe('10/2/26, 12:30 AM');
	});
});

describe('the formatters', () => {
	it('are made once for the dates and numbers of a list', () => {
		const made = [vi.spyOn(Intl, 'DateTimeFormat'), vi.spyOn(Intl, 'NumberFormat')];
		for (let day = 10; day < 30; day++) {
			formatDate(`2026-10-${day}`, { weekday: 'long', year: '2-digit' });
			formatNumber(day, { minimumFractionDigits: 7 });
		}
		expect(made.map((each) => each.mock.calls.length)).toEqual([1, 1]);
	});
});

describe('formatDecimal', () => {
	it('writes every digit the API sends, before the separator and after it', () => {
		expect(formatDecimal('0.28754')).toBe('0.28754');
		expect(formatDecimal('0.0004')).toBe('0.0004');
		expect(formatDecimal('12345678901234567.89')).toBe('12,345,678,901,234,567.89');
	});

	it('writes as few as asked for', () => {
		expect(formatDecimal('0.28754', { maximumFractionDigits: 1 })).toBe('0.3');
	});
});

describe('formatMoney', () => {
	it('writes a known currency as the browser does', () => {
		expect(formatMoney('12.5', 'EUR')).toBe('€12.50');
		expect(formatMoney('1200', 'JPY')).toBe('¥1,200');
	});

	it('rounds no price per unit', () => {
		expect(formatMoney('0.2875', 'EUR')).toBe('€0.2875');
		expect(formatMoney('0.2875', 'EURO')).toBe('0.2875 EURO');
	});

	it('writes an unknown currency plainly instead of failing', () => {
		expect(formatMoney('12.5', 'EURO')).toBe('12.50 EURO');
	});
});

describe('one way to format', () => {
	const before = getLocale();
	afterEach(() => {
		setLocale(before, { reload: false });
	});

	it('writes a moment medium or short', () => {
		setLocale('de', { reload: false });
		expect(formatMoment('2026-11-05T13:03:00Z')).toBe(
			formatDate('2026-11-05T13:03:00Z', { dateStyle: 'medium', timeStyle: 'short' })
		);
		expect(formatMoment('2026-11-05T13:03:00Z', 'short')).toBe('05.11.26, 14:03');
		// With seconds only where a log's entries lie seconds apart.
		expect(formatMoment('2026-11-05T13:03:27Z', 'medium', true)).toBe('05.11.2026, 14:03:27');
		expect(formatMoment('2026-11-05T13:03:27Z', 'short', true)).toBe('05.11.26, 14:03:27');
	});

	it('writes a time of day alone, with seconds in such a log', () => {
		setLocale('de', { reload: false });
		expect(formatTime('2026-11-05T13:03:27Z')).toBe('14:03');
		expect(formatTime('2026-11-05T13:03:27Z', true)).toBe('14:03:27');
	});

	it('quotes as the language quotes', () => {
		setLocale('de', { reload: false });
		expect(quoted('Rechnungen')).toBe('„Rechnungen“');
		setLocale('en', { reload: false });
		expect(quoted('Invoices')).toBe('“Invoices”');
	});

	it('lists in the locale of dates and numbers', () => {
		setLocale('de', { reload: false });
		expect(listLocale()).toMatch(/^de-/);
		expect(formatList(['A', 'B', 'C'])).toBe('A, B und C');
		expect(formatList(['A', 'B', 'C'], 'disjunction')).toBe('A, B oder C');
		expect(formatList(['A'])).toBe('A');
		setLocale('en', { reload: false });
		expect(formatList(['A', 'B'])).toBe('A and B');
	});

	it("names the browser's time zone", () => {
		expect(browserZone()).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
	});
});
