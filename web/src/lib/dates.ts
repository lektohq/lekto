/**
 * Days as the API writes them (`YYYY-MM-DD`) and the small helpers around them. A day has no
 * time zone: read as a calendar day it stays the same day everywhere.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */

export const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

/** Whether `text` is a `YYYY-MM-DD` day. */
export function isIsoDay(text: string): boolean {
	return ISO_DAY.test(text);
}

/** The day a document stands under: its document date, else the moment it came in. */
export function dayOf(document: { document_date: string | null; created_at: string }): string {
	return document.document_date ?? document.created_at;
}

/** A day in milliseconds. */
export const DAY_MS = 24 * 60 * 60 * 1000;

/** How many days lie from `from` to `to`, to the nearest; negative where `to` is earlier. */
export function daysBetween(from: Date | number, to: Date | number): number {
	return Math.round((Number(to) - Number(from)) / DAY_MS);
}

/** The day `text` writes, as `YYYY-MM-DD`, or null where the calendar has none: in each
 * spelling the API reads (Python's `date.fromisoformat`, also `20240115`, `2024-W03-1` and
 * `2024-W03`, its Monday). */
export function readIsoDay(text: string): string | null {
	const found = /^(\d{4})(-?)(?:(\d{2})\2(\d{2})|W(\d{2})(?:\2([1-7]))?)$/.exec(text);
	if (!found || found[1] === '0000') return null;
	const [, year, , month, day, week, weekday = '1'] = found;
	if (week === undefined) {
		const written = `${year}-${month}-${day}`;
		const at = Date.parse(`${written}T00:00:00Z`);
		return !Number.isNaN(at) && isoDayUtc(at) === written ? written : null;
	}
	// The first week holds the 4th of January, and each week lies in the year of its Thursday.
	const fourth = Date.parse(`${year}-01-04T00:00:00Z`);
	const first = fourth - ((new Date(fourth).getUTCDay() + 6) % 7) * DAY_MS;
	const monday = first + (Number(week) - 1) * 7 * DAY_MS;
	if (!isoDayUtc(monday + 3 * DAY_MS).startsWith(`${year}-`)) return null;
	const written = isoDayUtc(monday + (Number(weekday) - 1) * DAY_MS);
	return isIsoDay(written) ? written : null; // past the year 9999 there is none
}

/** `7` as `07`. */
export function pad2(value: number): string {
	return String(value).padStart(2, '0');
}

/** A year as the API writes it: `26` as `0026`. */
export function isoYear(year: number): string {
	return String(year).padStart(4, '0');
}

/** The day at midnight in the browser's time: shown, it stays the same calendar day, in the year
 * written (`new Date(26, …)` is 1926). */
export function localDay(day: string): Date {
	const [year, month, date] = day.split('-').map(Number);
	const at = new Date(2000, 0, 1);
	at.setFullYear(year, month - 1, date);
	return at;
}

/** Midnight UTC of a day in milliseconds, in the year given (`Date.UTC` takes the years 0 to 99
 * for 1900 to 1999). `month` counts from 1; beyond its month a day runs on, 0 is the last of the
 * month before. */
export function utcTime(year: number, month: number, date: number): number {
	return new Date(0).setUTCFullYear(year, month - 1, date);
}

/** The day at midnight UTC: for arithmetic on days, which no time zone then moves. */
export function utcDay(day: string): Date {
	const [year, month, date] = day.split('-').map(Number);
	return new Date(utcTime(year, month, date));
}

/** The ISO day of `at` in the browser's time. */
export function isoDayLocal(at: Date): string {
	return `${isoYear(at.getFullYear())}-${pad2(at.getMonth() + 1)}-${pad2(at.getDate())}`;
}

const calendars = new Map<string, Intl.DateTimeFormat>();

/** The calendar of a time zone, made once. */
function calendarOf(zone: string): Intl.DateTimeFormat {
	const made =
		calendars.get(zone) ??
		new Intl.DateTimeFormat('en-US', {
			timeZone: zone,
			year: 'numeric',
			month: '2-digit',
			day: '2-digit'
		});
	calendars.set(zone, made);
	return made;
}

/** The ISO day of `at` in the time zone `zone` (an IANA name such as `Europe/Berlin`). */
export function isoDayIn(at: Date | number, zone: string): string {
	const parts = calendarOf(zone).formatToParts(at);
	const part = (type: Intl.DateTimeFormatPartTypes) =>
		parts.find((each) => each.type === type)?.value ?? '';
	return `${part('year')}-${part('month')}-${part('day')}`;
}

/** The ISO day of a UTC time. */
export function isoDayUtc(at: Date | number): string {
	return new Date(at).toISOString().slice(0, 10);
}

/** The number of the last day of a month (`month` 1 to 12). */
export function lastDayOfMonth(year: number, month: number): number {
	return new Date(utcTime(year, month + 1, 0)).getUTCDate();
}

/** The month after `month` (`YYYY-MM`). */
export function nextMonth(month: string): string {
	const [year, number] = month.split('-').map(Number);
	return isoDayUtc(utcTime(year, number + 1, 1)).slice(0, 7);
}
