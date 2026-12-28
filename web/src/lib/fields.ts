/** Field values between the API's form and the text a form field holds.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`. */
import type { components } from '#lib/api/schema.ts';
import { everyOf } from '#lib/every-of.ts';
import { m } from '#lib/paraglide/messages.js';
import { readNumber, shownNumber } from '#lib/i18n.ts';
import { session } from '#lib/session.svelte.ts';

export type ApiValue = components['schemas']['DocumentDetails']['fields'][string];
export type FieldType = components['schemas']['FieldType'];
/** Text for most types; `true`/`false`/'' for yes/no; amount and currency for money; start
 * and end (`YYYY-MM-DD`) for a period. */
export type InputValue = string | { amount: string; currency: string } | Period;
export type Period = components['schemas']['PeriodValue'];
export type Money = components['schemas']['MoneyValue'];

export function isMoney(value: unknown): value is Money {
	return typeof value === 'object' && value !== null && 'amount' in value && 'currency' in value;
}

/** An amount to fill in, in the currency of the instance. */
export function emptyMoney(): Money {
	return { amount: '', currency: session.currency };
}

export function isPeriod(value: unknown): value is Period {
	return typeof value === 'object' && value !== null && 'start' in value && 'end' in value;
}

/** The data types of a field definition, in the order the field dialog offers them. */
export const FIELD_TYPES = everyOf<FieldType>()([
	'text',
	'number',
	'amount',
	'date',
	'boolean',
	'choice',
	'link',
	'period'
]);

const TYPE_LABELS: Record<FieldType, () => string> = {
	text: m.field_def_type_text,
	number: m.field_def_type_number,
	amount: m.field_def_type_amount,
	date: m.field_def_type_date,
	boolean: m.field_def_type_boolean,
	choice: m.field_def_type_choice,
	link: m.field_def_type_link,
	period: m.field_def_type_period
};

/** Where the value of a field comes from, as its dialog offers it. */
export const ASSIGNMENT_LABELS: Record<components['schemas']['Assignment'], () => string> = {
	auto: m.field_def_auto,
	manual: m.field_def_manual,
	template: m.field_def_template
};

export function isFieldType(value: unknown): value is FieldType {
	return typeof value === 'string' && (FIELD_TYPES as readonly string[]).includes(value);
}

export function fieldTypeLabel(type: FieldType): string {
	return TYPE_LABELS[type]();
}

/** The value an empty field starts from; an amount in the currency of the instance. */
export function emptyValue(type: FieldType): InputValue {
	if (type === 'amount') return emptyMoney();
	if (type === 'period') return { start: '', end: '' };
	return '';
}

export function toInput(type: FieldType, value: ApiValue | undefined): InputValue {
	if (value === undefined || value === null) return emptyValue(type);
	if (type === 'amount' && isMoney(value)) return { ...value, amount: shownNumber(value.amount) };
	if (type === 'period' && isPeriod(value)) return { ...value };
	if (type === 'boolean') return value === true ? 'true' : value === false ? 'false' : '';
	if (type === 'number') return shownNumber(String(value));
	return String(value);
}

/** The value for the API, or null when the field is empty (which removes the value). */
export function toApi(type: FieldType, value: InputValue): ApiValue | null {
	if (type === 'amount') {
		if (!isMoney(value)) return null;
		const amount = readNumber(value.amount);
		return amount === '' ? null : { amount, currency: value.currency.trim().toUpperCase() };
	}
	if (type === 'period') {
		// One date given is that day.
		const start = isPeriod(value) ? value.start.trim() : '';
		const end = isPeriod(value) ? value.end.trim() : '';
		if (start === '' && end === '') return null;
		return { start: start || end, end: end || start };
	}
	const text = typeof value === 'string' ? value.trim() : '';
	if (text === '') return null;
	if (type === 'boolean') return text === 'true';
	if (type === 'number') return readNumber(text);
	return text;
}

/** Whether two values are equal. */
export function sameValue(a: ApiValue | null | undefined, b: ApiValue | null | undefined): boolean {
	return canonical(a ?? null) === canonical(b ?? null);
}

/** JSON with the keys of objects in order: `{start, end}` equals `{end, start}`. */
function canonical(value: unknown): string {
	return JSON.stringify(value, (_key, item: unknown) =>
		typeof item === 'object' && item !== null && !Array.isArray(item)
			? Object.fromEntries(Object.entries(item).sort(([a], [b]) => a.localeCompare(b)))
			: item
	);
}
