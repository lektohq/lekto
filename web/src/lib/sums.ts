/**
 * The sums of a lens (web/DESIGN.md, "Sums"): of the amount and number fields its cards show,
 * over all its hits in the head (the API's), over the documents a group or the selection holds
 * (added up here, exactly); an amount per currency.
 */
import type { components } from '#lib/api/schema.ts';
import { isMoney } from '#lib/fields.ts';
import { formatMoney, formatNumber } from '#lib/i18n.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';

export type FieldSum = components['schemas']['FieldSumOut'];

/** The fields of `fields` a list adds up: amounts and numbers. */
export function summedFields(fields: readonly FieldDefinition[]): FieldDefinition[] {
	return fields.filter((field) => field.data_type === 'amount' || field.data_type === 'number');
}

const DECIMAL = /^(-?)(\d*)(?:\.(\d*))?$/;

/** The sum of decimal texts (`"0.10"`, `"12"`), exactly, as decimal text; null for none. */
export function addDecimals(values: readonly string[]): string | null {
	const parsed = values.flatMap((value) => {
		const match = DECIMAL.exec(value.trim());
		return match ? [{ sign: match[1], whole: match[2] || '0', part: match[3] ?? '' }] : [];
	});
	if (parsed.length === 0) return null;
	const scale = Math.max(...parsed.map((value) => value.part.length));
	let total = 0n;
	for (const { sign, whole, part } of parsed) {
		const units = BigInt(whole + part.padEnd(scale, '0'));
		total += sign === '-' ? -units : units;
	}
	const negative = total < 0n;
	const digits = (negative ? -total : total).toString().padStart(scale + 1, '0');
	const whole = digits.slice(0, digits.length - scale);
	const part = digits.slice(digits.length - scale);
	return `${negative ? '-' : ''}${whole}${scale > 0 ? `.${part}` : ''}`;
}

/** The sums of `fields` over `documents` (their `fields` values), by field and currency. */
export function sumsOf(
	documents: readonly { fields?: Record<string, unknown> }[],
	fields: readonly FieldDefinition[]
): FieldSum[] {
	return fields.flatMap((field) => {
		const byCurrency = new Map<string | null, string[]>();
		for (const document of documents) {
			const value = document.fields?.[field.id];
			const [currency, amount] = isMoney(value)
				? [value.currency, value.amount]
				: typeof value === 'string'
					? [null, value]
					: [undefined, undefined];
			if (amount === undefined || currency === undefined) continue;
			byCurrency.set(currency, [...(byCurrency.get(currency) ?? []), amount]);
		}
		return [...byCurrency]
			.sort(([a], [b]) => (a ?? '').localeCompare(b ?? ''))
			.flatMap(([currency, amounts]) => {
				const total = addDecimals(amounts);
				return total === null
					? []
					: [{ field_id: field.id, currency, total, documents: amounts.length }];
			});
	});
}

/** The sums of one field in words: `2.931,40 €`, with more currencies `2.931,40 € + 89,00
 * CHF`, the largest share first; null where it has none. */
export function sumText(sums: readonly FieldSum[], field: FieldDefinition): string | null {
	const own = sums
		.filter((sum) => sum.field_id === field.id)
		.sort((a, b) => b.documents - a.documents);
	if (own.length === 0) return null;
	return own
		.map((sum) =>
			sum.currency === null ? formatNumber(Number(sum.total)) : formatMoney(sum.total, sum.currency)
		)
		.join(' + ');
}

/** The sums of `fields` in a line, each with its field's name (`Brutto 12.750,00 € · Netto
 * 8.193,54 €`); a single field without it where `named` is false (a group's title); null
 * where none has a sum. */
export function sumLine(
	sums: readonly FieldSum[],
	fields: readonly FieldDefinition[],
	named = true
): string | null {
	const parts = fields.flatMap((field) => {
		const text = sumText(sums, field);
		return text === null ? [] : [{ name: field.name, text }];
	});
	if (parts.length === 0) return null;
	if (!named && fields.length === 1) return parts[0].text;
	return parts.map((part) => `${part.name} ${part.text}`).join(' · ');
}
