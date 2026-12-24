import { describe, expect, it } from 'vitest';
import { formatMoney } from '#lib/i18n.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { addDecimals, sumLine, sumText, sumsOf, summedFields } from './sums.ts';
import { fieldOf } from '#lib/testing/master-data.ts';

const field = (id: string, data_type: FieldDefinition['data_type']) => fieldOf({ id, data_type });
const TOTAL = field('total', 'amount');
const HOURS = field('hours', 'number');

describe('the sums of a lens', () => {
	it('adds decimals exactly, whatever their scale and sign', () => {
		expect(addDecimals(['0.10', '0.20'])).toBe('0.30');
		expect(addDecimals(['1', '2.5', '-0.75'])).toBe('2.75');
		expect(addDecimals(['-5', '2'])).toBe('-3');
		expect(addDecimals(['0.05', '-0.10'])).toBe('-0.05');
		expect(addDecimals([])).toBeNull();
	});

	it('adds up amounts and numbers only, an amount per currency', () => {
		expect(summedFields([TOTAL, field('due', 'date'), HOURS])).toStrictEqual([TOTAL, HOURS]);
		const documents = [
			{ fields: { total: { amount: '0.10', currency: 'EUR' }, hours: '1.5' } },
			{ fields: { total: { amount: '89', currency: 'CHF' } } },
			{ fields: { total: { amount: '0.20', currency: 'EUR' } } },
			{ fields: {} }
		];
		expect(sumsOf(documents, [TOTAL, HOURS])).toStrictEqual([
			{ field_id: 'total', currency: 'CHF', total: '89', documents: 1 },
			{ field_id: 'total', currency: 'EUR', total: '0.30', documents: 2 },
			{ field_id: 'hours', currency: null, total: '1.5', documents: 1 }
		]);
	});

	it('writes the currency most documents have first', () => {
		const sums = [
			{ field_id: 'total', currency: 'CHF', total: '89', documents: 1 },
			{ field_id: 'total', currency: 'EUR', total: '2931.40', documents: 14 }
		];
		expect(sumText(sums, TOTAL)).toBe(
			`${formatMoney('2931.40', 'EUR')} + ${formatMoney('89', 'CHF')}`
		);
		expect(sumText(sums, HOURS)).toBeNull();
	});

	it('names each field in a line, a single one in the title of a group not', () => {
		const sums = [
			{ field_id: 'total', currency: 'EUR', total: '12', documents: 2 },
			{ field_id: 'hours', currency: null, total: '3', documents: 1 }
		];
		const euros = formatMoney('12', 'EUR');
		expect(sumLine(sums, [TOTAL, HOURS])).toBe(`total ${euros} · hours 3`);
		expect(sumLine(sums, [TOTAL], false)).toBe(euros);
		expect(sumLine(sums, [TOTAL, HOURS], false)).toBe(`total ${euros} · hours 3`);
		expect(sumLine([], [TOTAL])).toBeNull();
	});

	it('writes a large sum with every digit', () => {
		const digits = (text: string | null) => (text ?? '').replace(/\D/g, '');
		const amount = [
			{ field_id: 'total', currency: 'EUR', total: '12345678901234567.89', documents: 2 }
		];
		const number = [
			{ field_id: 'hours', currency: null, total: '123456789012345678', documents: 2 }
		];
		expect(digits(sumText(amount, TOTAL))).toBe('1234567890123456789');
		expect(digits(sumText(number, HOURS))).toBe('123456789012345678');
	});
});
