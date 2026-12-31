// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { emptyValue, isMoney, isPeriod, sameValue, toApi, toInput } from './fields.ts';
import { session } from './session.svelte.ts';

describe('field values', () => {
	const before = { locale: getLocale(), currency: session.currency };
	afterEach(() => {
		setLocale(before.locale, { reload: false });
		session.currency = before.currency;
	});

	it('keeps text and trims it', () => {
		expect(toApi('text', '  Hello ')).toBe('Hello');
		expect(toInput('text', 'Hello')).toBe('Hello');
	});

	it('removes a value when the field is empty', () => {
		expect(toApi('text', '  ')).toBeNull();
		expect(toApi('amount', { amount: '', currency: 'EUR' })).toBeNull();
		expect(toApi('boolean', '')).toBeNull();
	});

	it('reads and shows a number in the language of the UI', () => {
		setLocale('de', { reload: false });
		expect(toApi('number', '1.234,5')).toBe('1234.5');
		expect(toApi('number', '12,5')).toBe('12.5');
		expect(toInput('number', '1234.5')).toBe('1234,5');
		// A dot groups only three digits; any other is the decimal point, as the server reads it.
		expect(toApi('number', '12.50')).toBe('12.50');
		expect(toApi('amount', { amount: '12.50', currency: 'EUR' })).toEqual({
			amount: '12.50',
			currency: 'EUR'
		});
		expect(toApi('number', '1.234')).toBe('1234');
		// More than three digits before a dot are no group.
		expect(toApi('number', '1234.567')).toBe('1234.567');
		expect(toApi('number', '1.234.567,89')).toBe('1234567.89');
		expect(toApi('number', '1 234,5')).toBe('1234.5');
		expect(toApi('number', '-12,5')).toBe('-12.5');
		// The minus sign and the dash of a printed document.
		expect(toApi('number', '\u2212 12,5')).toBe('-12.5');
		expect(toApi('number', '\u20131.234,5')).toBe('-1234.5');
		expect(toApi('number', ',5')).toBe('0.5');
		// What fits no notation goes to the API as typed, which refuses it.
		expect(toApi('number', '1.2.3')).toBe('1.2.3');
		expect(toApi('number', '1.234,5.6')).toBe('1.234,5.6');
		expect(toApi('number', "1.234'567,89")).toBe("1.234'567,89");
		setLocale('en', { reload: false });
		expect(toApi('number', '1,234.5')).toBe('1234.5');
		expect(toApi('number', '1,234')).toBe('1234');
		expect(toApi('number', '12,50')).toBe('12.50');
		expect(toInput('number', '1234.5')).toBe('1234.5');
	});

	it('reads and writes yes/no', () => {
		expect(toInput('boolean', false)).toBe('false');
		expect(toApi('boolean', 'false')).toBe(false);
		expect(toApi('boolean', 'true')).toBe(true);
	});

	it('writes money with an upper-case currency', () => {
		setLocale('de', { reload: false });
		expect(toInput('amount', { amount: '84.20', currency: 'EUR' })).toEqual({
			amount: '84,20',
			currency: 'EUR'
		});
		expect(toApi('amount', { amount: '84,20', currency: 'eur' })).toEqual({
			amount: '84.20',
			currency: 'EUR'
		});
	});

	it('starts an amount in the currency of the instance', () => {
		session.currency = 'CHF';
		expect(emptyValue('amount')).toEqual({ amount: '', currency: 'CHF' });
		expect(toApi('amount', emptyValue('amount'))).toBeNull();
	});

	it('writes a period, one date as that day', () => {
		const september = { start: '2026-09-01', end: '2026-09-30' };
		expect(toInput('period', september)).toEqual(september);
		expect(toApi('period', { start: ' 2026-09-01', end: '2026-09-30 ' })).toEqual(september);
		const day = { start: '2026-09-15', end: '2026-09-15' };
		expect(toApi('period', { ...day, end: '' })).toEqual(day);
		expect(toApi('period', { ...day, start: '' })).toEqual(day);
		expect(toApi('period', emptyValue('period'))).toBeNull();
		expect(isPeriod(september) && !isMoney(september)).toBe(true);
		expect(isMoney({ amount: '1', currency: 'EUR' }) && !isPeriod({ amount: '1' })).toBe(true);
	});

	it('compares objects whatever the order of their keys', () => {
		expect(
			sameValue(
				{ start: '2026-09-01', end: '2026-09-30' },
				{ end: '2026-09-30', start: '2026-09-01' }
			)
		).toBe(true);
		expect(
			sameValue(
				{ start: '2026-09-01', end: '2026-09-30' },
				{ start: '2026-09-01', end: '2026-09-29' }
			)
		).toBe(false);
	});

	it('compares values', () => {
		expect(sameValue({ amount: '1', currency: 'EUR' }, { amount: '1', currency: 'EUR' })).toBe(
			true
		);
		expect(sameValue(undefined, null)).toBe(true);
		expect(sameValue('a', 'b')).toBe(false);
	});
});
