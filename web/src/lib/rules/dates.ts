/**
 * The day a rule with the trigger `date` reaches from a document's base date, as the backend
 * counts it (`lekto.core.domain.dates`): shifted first, then to the end of the month, quarter
 * or year; the last day of a month stays the last day of a month. Days are ISO texts
 * (`2026-03-31`), counted in UTC so that no zone moves them.
 */
import type { components } from '#lib/api/schema.ts';
import { isPeriod } from '#lib/fields.ts';
import type { DateNode } from '#lib/rules/model.ts';

type Listed = components['schemas']['ListedDocument'];

const DAY = 86_400_000;

function parse(day: string): Date | null {
	const found = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
	return found ? new Date(Date.UTC(+found[1], +found[2] - 1, +found[3])) : null;
}

function format(day: Date): string {
	return day.toISOString().slice(0, 10);
}

function lastDay(year: number, month: number): number {
	return new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
}

function plusMonths(day: Date, months: number): Date {
	const year = day.getUTCFullYear();
	const month = day.getUTCMonth();
	const index = month + months;
	const targetYear = year + Math.floor(index / 12);
	const targetMonth = ((index % 12) + 12) % 12;
	const last = lastDay(targetYear, targetMonth);
	const kept = day.getUTCDate() === lastDay(year, month) ? last : Math.min(day.getUTCDate(), last);
	return new Date(Date.UTC(targetYear, targetMonth, kept));
}

/** The day `date` reaches from the base day `base`; null if `base` is no day. */
export function reachedDay(base: string, date: DateNode): string | null {
	let day = parse(base);
	if (!day) return null;
	if (date.direction !== 'on') {
		const count = date.direction === 'before' ? -date.count : date.count;
		switch (date.unit) {
			case 'days':
				day = new Date(day.getTime() + count * DAY);
				break;
			case 'weeks':
				day = new Date(day.getTime() + count * 7 * DAY);
				break;
			case 'months':
				day = plusMonths(day, count);
				break;
			case 'years':
				day = plusMonths(day, 12 * count);
				break;
		}
	}
	if (Number.isNaN(day.getTime())) return null;
	if (date.endOf !== null) {
		const month = day.getUTCMonth();
		const last =
			date.endOf === 'month'
				? month
				: date.endOf === 'quarter'
					? Math.floor(month / 3) * 3 + 2
					: 11;
		const year = day.getUTCFullYear();
		day = new Date(Date.UTC(year, last, lastDay(year, last)));
	}
	return format(day);
}

/** A document's base date for `date`: its document date, the day it came in, or a field's
 * value (of a period its start or end); null where it has none. */
export function baseOf(
	document: Pick<Listed, 'document_date' | 'created_at' | 'fields'>,
	date: DateNode
): string | null {
	switch (date.base) {
		case 'document_date':
			return document.document_date;
		case 'added':
			return format(new Date(document.created_at));
		case 'field': {
			const value = date.fieldId ? document.fields[date.fieldId] : undefined;
			if (isPeriod(value)) return date.bound === 'end' ? value.end : value.start;
			return typeof value === 'string' ? value : null;
		}
	}
}

/** The query that finds a document to show the trigger with: the next one whose base date is
 * today or later (the newest one for the day it came in), in `spaceId` where given. */
export function sampleQuery(
	date: DateNode,
	today: string,
	spaceId: string | null
): Record<string, string | number | string[]> {
	const space: Record<string, string[]> = spaceId ? { space_id: [spaceId] } : {};
	switch (date.base) {
		case 'document_date':
			return { ...space, limit: 1, sort: 'document_date', document_date_from: today };
		case 'added':
			return { ...space, limit: 1, sort: '-created_at' };
		case 'field':
			return {
				...space,
				limit: 1,
				sort: 'field',
				sort_field_id: date.fieldId ?? '',
				field_id: date.fieldId ?? '',
				field_from: today
			};
	}
}
