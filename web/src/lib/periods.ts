/**
 * Periods (a field type): spans of days, both ends included, as `YYYY-MM-DD` start and end.
 * They are written in ISO 8601, a quarter in the usual form: `2026`, `2026-Q2`, `2026-03`,
 * `2026-W17`, a day as `2026-03-31`, else its ends, `2026-03-01/2026-03-14`. Read are these forms
 * and those a document writes (`KW 17/2026`, `2. Quartal 2026`, `03/2026`, `März 2026`,
 * `31.03.2026`, `31. März 2026`), and a span of any two (`01.03.2026–14.03.2026`), its start
 * without what the end says for both (`01.03.–14.03.2026`, `1. bis 14. März 2026`, `08 bis
 * 10/2026`), or the end without the month of the start (`March 1-14, 2026`). The core reads them
 * so in a document; both are held to `period-cases.json`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents-lists.md`.
 */
import { isIsoDay, isoDayUtc, isoYear, pad2, utcDay, utcTime, DAY_MS } from '#lib/dates.ts';
import type { Period } from '#lib/fields.ts';

/** What a period is, by its ends (as the API's `PeriodKind`). */
export type PeriodKind = 'day' | 'week' | 'month' | 'quarter' | 'year' | 'span';

/** The last day of a month (`month` from 1). */
const lastOfMonth = (year: number, month: number): number => utcTime(year, month + 1, 0);

export function periodKind(start: string, end: string): PeriodKind {
	const first = utcDay(start);
	const last = utcDay(end).getTime();
	const [year, month] = [first.getUTCFullYear(), first.getUTCMonth() + 1];
	if (last === first.getTime()) return 'day';
	if (first.getUTCDay() === 1 && last === first.getTime() + 6 * DAY_MS) return 'week';
	if (first.getUTCDate() === 1) {
		if (last === lastOfMonth(year, month)) return 'month';
		if (month % 3 === 1 && last === lastOfMonth(year, month + 2)) return 'quarter';
		if (month === 1 && last === lastOfMonth(year, 12)) return 'year';
	}
	return 'span';
}

/** ISO 8601 week and its year: the week with the year's first Thursday is week 1. */
function isoWeek(day: Date): [number, number] {
	const thursday = new Date(day.getTime() + (3 - ((day.getUTCDay() + 6) % 7)) * DAY_MS);
	const year = thursday.getUTCFullYear();
	return [Math.floor((thursday.getTime() - utcTime(year, 1, 1)) / DAY_MS / 7) + 1, year];
}

/** A period in ISO 8601 (`2026-W17`, `2026-Q2`, …); empty while an end is missing. */
export function writePeriod(start: string, end: string): string {
	if (!isIsoDay(start) || !isIsoDay(end) || end < start) return '';
	const first = utcDay(start);
	switch (periodKind(start, end)) {
		case 'day':
			return start;
		case 'week': {
			const [week, year] = isoWeek(first);
			return `${isoYear(year)}-W${pad2(week)}`;
		}
		case 'month':
			return start.slice(0, 7);
		case 'quarter':
			return `${start.slice(0, 4)}-Q${first.getUTCMonth() / 3 + 1}`;
		case 'year':
			return start.slice(0, 4);
		case 'span':
			return `${start}/${end}`;
	}
}

const span = (from: number, to: number): Period => ({ start: isoDayUtc(from), end: isoDayUtc(to) });

function day(year: number, month: number, date: number): Period | null {
	const at = new Date(utcTime(year, month, date));
	if (at.getUTCMonth() !== month - 1 || at.getUTCDate() !== date) return null;
	return span(at.getTime(), at.getTime());
}

function week(year: number, number: number): Period | null {
	const fourth = utcTime(year, 1, 4); // always in week 1
	const monday =
		fourth - ((new Date(fourth).getUTCDay() + 6) % 7) * DAY_MS + (number - 1) * 7 * DAY_MS;
	const [found] = isoWeek(new Date(monday));
	if (number < 1 || found !== number) return null; // week 53 of a year with 52
	return span(monday, monday + 6 * DAY_MS);
}

function month(year: number, number: number | null): Period | null {
	if (number === null || number < 1 || number > 12) return null;
	return span(utcTime(year, number, 1), lastOfMonth(year, number));
}

function quarter(year: number, number: number): Period {
	return span(utcTime(year, number * 3 - 2, 1), lastOfMonth(year, number * 3));
}

/** Month names to read: German and English, without umlauts (`Maerz`), any three or more
 * letters of one (`Sept`, `Mär`); besides, the abbreviation that is none, `Mrz` (DIN 5008, on
 * payslips and statements), and Austria's `Jänner` with its `Jän`. */
const MONTH_NAMES = [
	['januar', 'january', 'jaenner'],
	['februar', 'february'],
	['maerz', 'march', 'mrz'],
	['april'],
	['mai', 'may'],
	['juni', 'june'],
	['juli', 'july'],
	['august'],
	['september'],
	['oktober', 'october'],
	['november'],
	['dezember', 'december']
];

function monthOf(word: string): number | null {
	const plain = word.toLowerCase().replace(/ä/g, 'ae');
	if (plain.length < 3) return null;
	const index = MONTH_NAMES.findIndex((names) => names.some((name) => name.startsWith(plain)));
	return index < 0 ? null : index + 1;
}

const FORMS: [RegExp, (found: string[]) => Period | null][] = [
	// ISO 8601: 2026-03-31, 2026-W17, 2026-03, 2026-Q2, 2026
	[/^(\d{4})-(\d{2})-(\d{2})$/, ([, y, mo, d]) => day(+y, +mo, +d)],
	[/^(\d{4})-?w(\d{1,2})$/i, ([, y, w]) => week(+y, +w)],
	[/^(\d{4})-(\d{2})$/, ([, y, mo]) => month(+y, +mo)],
	[/^(\d{4})\s*-?\s*q([1-4])$/i, ([, y, q]) => quarter(+y, +q)],
	[/^(\d{4})$/, ([, y]) => span(utcTime(+y, 1, 1), lastOfMonth(+y, 12))],
	// 31.03.2026, 03/2026
	[/^(\d{1,2})\.\s*(\d{1,2})(?:\.\s*|\s+)(\d{4})$/, ([, d, mo, y]) => day(+y, +mo, +d)],
	[/^(\d{1,2})\s*[/.]\s*(\d{4})$/, ([, mo, y]) => month(+y, +mo)],
	// KW 17/2026, 17. KW 2026
	[
		/^(?:kw|wk?|(?:calendar )?week|(?:kalender)?woche)\.?\s*(\d{1,2})\s*[/,.\s]\s*(\d{4})$/i,
		([, w, y]) => week(+y, +w)
	],
	[/^(\d{1,2})\.\s*(?:kw|(?:kalender)?woche)\s*[/,\s]\s*(\d{4})$/i, ([, w, y]) => week(+y, +w)],
	// Q2 2026, 2. Quartal 2026
	[/^(?:q|quartal|quarter)\s*([1-4])\s*[/,\s-]?\s*(\d{4})$/i, ([, q, y]) => quarter(+y, +q)],
	[/^([1-4])\.\s*quart(?:al|er)\s*[/,\s]\s*(\d{4})$/i, ([, q, y]) => quarter(+y, +q)],
	// 31. März 2026, March 31, 2026, März 2026
	[
		/^(\d{1,2})(?:st|nd|rd|th|\.)?\s*(\p{L}+)\.?\s*(\d{4})$/iu,
		([, d, name, y]) => day(+y, monthOf(name) ?? 0, +d)
	],
	[
		/^(\p{L}+)\.?\s*(\d{1,2})(?:st|nd|rd|th)?(?:,\s*|\s+)(\d{4})$/iu,
		([, name, d, y]) => day(+y, monthOf(name) ?? 0, +d)
	],
	[/^(\p{L}+)\.?\s*[/,]?\s*(\d{4})$/u, ([, name, y]) => month(+y, monthOf(name))]
];

/** The years the API knows days of. */
const known = ({ start, end }: Period): boolean =>
	isIsoDay(start) && isIsoDay(end) && start >= '0001-01-01';

function readOne(text: string): Period | null {
	for (const [form, read] of FORMS) {
		const found = form.exec(text);
		if (!found) continue;
		const period = read(found);
		return period && known(period) ? period : null;
	}
	return null;
}

// Between the two ends of a span: `/`, a dash, `bis`, `to`.
const BETWEEN =
	/\s*[/–—-]\s*|\s+(?:bis(?: zum| einschl\.?| einschließlich)?|to|until|through)\s+/gi;

// A start that counts weeks or quarters, its word before or behind the number.
const COUNTED: [string, RegExp][] = [
	[
		'KW',
		/^(?:(?:kw|wk?|(?:calendar )?week|(?:kalender)?woche)\.?\s*\d|\d+\.\s*(?:kw|(?:kalender)?woche)\b)/i
	],
	['Q', /^(?:(?:q|quartal|quarter)\s*\d|\d\.\s*quart(?:al|er)\b)/i]
];

// A number and a year, without a word for what it counts.
const BARE = /^\d+\s*[/,.\s]\s*\d{4}$/;

/** The period `text` writes as the end of a span from `from`. A number and a year count what the
 * start counts: `12/2026` is a week after `KW 10`, `3/2026` a quarter after `Q1`, else a month. A
 * month too where there is no such quarter and the start names its own year: `Q1 2026 – 12/2026`.
 * After a day that names its month first, it is a day of that month: `September 1-30, 2026`. */
function endOf(text: string, from: string): Period | null {
	const unit = BARE.test(text) && COUNTED.find(([, counts]) => counts.test(from))?.[0];
	const counted = unit ? readOne(`${unit} ${text}`) : null;
	const month = /^(\p{L}+)\.?\s*\d{1,2}(?:st|nd|rd|th)?$/iu.exec(from)?.[1];
	if (month && monthOf(month) && /^\d{1,2}(?:st|nd|rd|th)?(?:,\s*|\s+)\d{4}$/i.test(text))
		return readOne(`${month} ${text}`);
	return counted ?? (unit && !readOne(from) ? null : readOne(text));
}

/** The period `text`, a start without a year, writes in `year` before the end `to`. A number
 * alone is what the end counts: a day of its month (`1.` before `30. September 2026`), a quarter
 * or week (`1.` before `3. Quartal 2026`), or where the two stand `apart` a month (`08 bis
 * 10/2026`; `08-10/2026` and `08/10/2026` are dates in the core or in no country's one form). */
function startIn(year: string, text: string, to: string, end: Period, apart: boolean) {
	if (!/^\d{1,2}\.?$/.test(text)) return readOne(`${text} ${year}`);
	const number = parseInt(text);
	if (end.start === end.end) return day(+year, +end.start.slice(5, 7), number);
	const unit = /^\d/.test(to) && COUNTED.find(([, counts]) => counts.test(to))?.[0];
	if (unit) return readOne(`${unit} ${number} ${year}`);
	const months = apart && !text.endsWith('.') && /^\d{1,2}\s*[/.]\s*\d{4}$/.test(to);
	return months ? month(+year, number) : null;
}

// A year with every day and week of any: 29 February and week 53.
const FULL_YEAR = '2020';

/** The span from the period `from` to the period `to`, with `between` as `BETWEEN` finds it. The
 * end says the year for both where the start has none (`01.09.` before `30.09.2026`), the year
 * before where the start would lie after it (`01.12.` before `31.01.2027`), but not within one
 * month (`30.09.-01.09.2026` is none), nor before a bare number after a `/`: `KW 38/10/2026`. A
 * year alone says nothing for the start: `5-2026` is no span. */
function readSpan(from: string, to: string, between: string): Period | null {
	const last = endOf(to, from);
	if (!last) return null;
	const year = /\d{4}/.exec(to)![0];
	let first = readOne(from);
	if (!first && to !== year) {
		const slash = between.includes('/');
		const apart = !slash && !between.startsWith('-');
		const inFullYear = to.replace(year, FULL_YEAR);
		const end = endOf(inFullYear, from);
		const start = end && startIn(FULL_YEAR, from, inFullYear, end, apart);
		if (!start) return null;
		const oneMonth = start.start === start.end && start.end.slice(0, 7) === end.end.slice(0, 7);
		const before = start.start > end.end && !oneMonth;
		if (before && slash && BARE.test(to)) return null;
		first = startIn(before ? `${isoYear(+year - 1)}` : year, from, to, last, apart);
	}
	return first && first.start <= last.end ? { start: first.start, end: last.end } : null;
}

/** The period `text` writes in one of the forms above, or null. */
export function readPeriod(text: string): Period | null {
	const plain = text.trim().replace(/\s+/g, ' ');
	if (plain === '') return null;
	const whole = readOne(plain);
	if (whole) return whole;
	// A span: the first period's start to the second's end, at the first cut that reads.
	for (const cut of plain.matchAll(BETWEEN)) {
		const [from, to] = [plain.slice(0, cut.index), plain.slice(cut.index + cut[0].length)];
		const span = readSpan(from, to, cut[0]);
		if (span) return span;
	}
	return null;
}
