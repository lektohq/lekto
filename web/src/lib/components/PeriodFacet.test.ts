import { cleanup, fireEvent, render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { monthPeriod, NO_FILTERS, yearPeriod } from '#lib/filters.ts';
import { formatDate, formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { QUICK_PICKS } from '#lib/period-label.ts';
import { phone } from '#lib/phone.svelte.ts';
import { monthName, panel, section } from '#lib/testing/filter-bar.ts';
import { fixedDate } from '#lib/testing/time.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import PeriodFacet from './PeriodFacet.svelte';

afterEach(() => {
	vi.restoreAllMocks();
	phone.override(null);
});

describe('PeriodFacet', () => {
	it('picks "last year" by the day it is clicked, not the day it opened', async () => {
		fixedDate(new Date(2026, 11, 31, 23, 59));
		const onchange = vi.fn();
		render(PeriodFacet, {
			years: [],
			undated: 0,
			period: { dateFrom: null, dateTo: null, period: null },
			showCounts: false,
			onchange
		});
		vi.setSystemTime(new Date(2027, 0, 1, 0, 1)); // past midnight, a new year
		await fireEvent.click(screen.getByRole('button', { name: QUICK_PICKS.last_year() }));
		expect(onchange).toHaveBeenCalledWith({
			dateFrom: '2026-01-01',
			dateTo: '2026-12-31',
			period: 'last_year'
		});
	});
});

describe('PeriodFacet while words search', () => {
	it('names and draws the months as it does the years, without their counts', () => {
		const year = new Date().getFullYear();
		render(PeriodFacet, {
			years: [
				{
					year,
					count: 9,
					months: [
						{ month: `${year}-03`, count: 7 },
						{ month: `${year}-05`, count: 2 }
					]
				}
			],
			undated: 4,
			period: { ...yearPeriod(year), period: null },
			showCounts: false,
			onchange: vi.fn()
		});
		const name = (month: number) =>
			formatDate(new Date(year, month, 1), { month: 'long', year: 'numeric' });
		const height = (button: HTMLElement) =>
			button.querySelector<HTMLElement>('span[aria-hidden="true"]')!.style.height;
		const march = screen.getByRole('button', { name: name(2) });
		const may = screen.getByRole('button', { name: name(4) });
		expect(screen.queryByRole('button', { name: new RegExp(formatNumber(7)) })).toBeNull();
		// Alike, whatever their counts.
		expect(height(march)).toBe(height(may));
		expect(height(march)).toBe('13px');
		// Nor does the line of the undated one name its count.
		expect(screen.queryByText(m.facet_undated({ count: formatNumber(4) }))).toBeNull();
	});
});

describe('the name of a year', () => {
	it('shows the year and its count as a tooltip, never as a title of its button', async () => {
		const user = userEvent.setup();
		const now = new Date().getFullYear();
		render(PeriodFacet, {
			years: [{ year: now, count: 12345, months: [] }],
			undated: 0,
			period: { dateFrom: null, dateTo: null, period: null },
			showCounts: true,
			onchange: vi.fn()
		});
		const label = m.facet_year_count({ year: String(now), count: formatNumber(12345) });
		const bar = screen.getByRole('button', { name: label });
		expect(bar.hasAttribute('title')).toBe(false);
		expect(bar.hasAttribute('data-tooltip-trigger')).toBe(true);
		expect(await tooltipOf(user, bar)).toContain(label);
	});
});

describe('the axis of the years', () => {
	const now = new Date().getFullYear();
	const years = (count: number) =>
		Array.from({ length: count }, (_, index) => ({ year: now - index, count: 1, months: [] }));
	const bars = () =>
		screen
			.getByRole('group', { name: m.facet_years() })
			.querySelectorAll<HTMLButtonElement>('button[data-year]');

	it('spans the whole archive, whatever the choice holds', async () => {
		const props = {
			archive: years(20).map((year) => year.year),
			undated: 0,
			period: { dateFrom: null, dateTo: null, period: null },
			showCounts: true,
			onchange: vi.fn()
		};
		const { rerender } = render(PeriodFacet, { ...props, years: years(20) });
		expect(bars()).toHaveLength(20);
		// Another filter leaves documents of two years: the bars stay where they stand, the
		// years without documents in the choice a line.
		await rerender({ years: years(2) });
		expect(bars()).toHaveLength(20);
		expect(bars()[0].dataset.year).toBe(String(now - 19));
		expect(bars()[0].querySelector('span')?.getAttribute('style')).toContain('height: 2px');
	});
});

describe('the bar "Früher" before a long gap', () => {
	const now = new Date().getFullYear();
	const NO_PERIOD = { dateFrom: null, dateTo: null, period: null };
	/** The years `of`, each with one document, or with `count` where it names one. */
	const yearsOf = (of: number[], count: Record<number, number> = {}) =>
		of.map((year) => ({ year, count: count[year] ?? 1, months: [] }));
	/** The years from `from` to this one. */
	const upToNow = (from: number) =>
		Array.from({ length: now - from + 1 }, (_, index) => from + index);
	/** Twenty years up to this one, before them a gap of nine empty years, two years, nine empty
	 * years, a year: "Früher" from forty years ago to the year before the twenty. */
	const ARCHIVE = [now - 40, now - 30, now - 29, ...upToNow(now - 19)];
	const group = () => screen.getByRole('group', { name: m.facet_years() });
	const earlier = () => group().querySelector<HTMLButtonElement>('button[data-earlier]');
	const years = () => [...group().querySelectorAll<HTMLButtonElement>('button[data-year]')];
	const name = (from: number, to: number, count: number) =>
		m.facet_earlier_count({ from: String(from), to: String(to), count: formatNumber(count) });
	const span = (from: number, to: number) => ({
		dateFrom: yearPeriod(from).dateFrom,
		dateTo: yearPeriod(to).dateTo,
		period: null
	});

	function facet(
		archive: number[],
		period: { dateFrom: string | null; dateTo: string | null; period: null } = NO_PERIOD,
		choice = yearsOf(archive)
	) {
		const onchange = vi.fn();
		const view = render(PeriodFacet, {
			years: choice,
			archive,
			undated: 0,
			period,
			showCounts: true,
			onchange
		});
		return { onchange, ...view };
	}

	it('stands only before a gap of five years or more without documents', () => {
		// No gap: every year a bar.
		const none = facet(upToNow(now - 9));
		expect(earlier()).toBeNull();
		expect(years()).toHaveLength(10);
		none.unmount();
		// Four empty years: still every year a bar.
		const four = facet([now - 10, ...upToNow(now - 5)]);
		expect(earlier()).toBeNull();
		expect(years()).toHaveLength(11);
		four.unmount();
		// Five: the axis begins after them, the year before them in "Früher".
		facet([now - 11, ...upToNow(now - 5)]);
		expect(earlier()?.getAttribute('aria-label')).toBe(name(now - 11, now - 6, 1));
		expect(years().map((bar) => Number(bar.dataset.year))).toEqual(upToNow(now - 5));
	});

	it('gathers every year before the last gap, the earlier ones too, and their documents', async () => {
		const { rerender } = facet(
			ARCHIVE,
			NO_PERIOD,
			yearsOf(ARCHIVE, { [now - 40]: 1, [now - 30]: 2, [now - 29]: 3, [now]: 12 })
		);
		const bar = () => earlier()!.querySelector('span')!.getAttribute('style');
		expect(earlier()!.getAttribute('aria-label')).toBe(name(now - 40, now - 20, 6));
		expect(bar()).toContain('height: 50%');
		expect(years()).toHaveLength(20);
		expect(years()[0].dataset.year).toBe(String(now - 19));
		// The marks name years of the axis.
		expect(screen.getByText(String(now - 19))).toBeTruthy();
		expect(screen.queryByText(String(now - 40))).toBeNull();
		// Another filter leaves no document of those years: a line, as a year without any.
		await rerender({ years: yearsOf([now]) });
		expect(earlier()!.getAttribute('aria-label')).toBe(name(now - 40, now - 20, 0));
		expect(bar()).toContain('height: 2px');
	});

	it('gathers the years beyond the last twenty, without a gap too', () => {
		// Twenty-seven years without a gap: the oldest seven in "Früher".
		const dense = facet(upToNow(now - 26));
		expect(earlier()?.getAttribute('aria-label')).toBe(name(now - 26, now - 20, 7));
		expect(years().map((bar) => Number(bar.dataset.year))).toEqual(upToNow(now - 19));
		dense.unmount();
		// After a gap still more than twenty: "Früher" reaches over the gap to the twenty.
		facet([now - 40, ...upToNow(now - 24)]);
		expect(earlier()?.getAttribute('aria-label')).toBe(name(now - 40, now - 20, 6));
		expect(years()).toHaveLength(20);
	});

	it('stands no higher than the highest year, and sets no scale of the years', () => {
		// Thirty years of one document, this one of two: "Früher" holds ten.
		const archive = upToNow(now - 29);
		facet(archive, NO_PERIOD, yearsOf(archive, { [now]: 2 }));
		const height = (bar: HTMLButtonElement) => bar.querySelector('span')!.getAttribute('style');
		expect(earlier()!.getAttribute('aria-label')).toBe(name(now - 29, now - 20, 10));
		expect(height(earlier()!)).toContain('height: 100%');
		expect(height(years().at(-1)!)).toContain('height: 100%');
		expect(height(years()[0])).toContain('height: 50%');
	});

	it('stands named under its bar, before the first year, on a desktop and on a phone', () => {
		for (const onPhone of [false, true]) {
			phone.override(onPhone);
			const view = facet(ARCHIVE);
			const word = screen.getByText(m.facet_earlier_mark());
			// The first year of the axis follows the word in its row: a word wider than its bar
			// and the gap after it moves the year on.
			expect(word.nextElementSibling?.textContent).toBe(String(now - 19));
			expect(word.getAttribute('style')).toContain('min-width');
			view.unmount();
			// Without the bar no word, and the first year at the start.
			const none = facet(upToNow(now - 9));
			expect(screen.queryByText(m.facet_earlier_mark())).toBeNull();
			expect(screen.getByText(String(now - 9))).toBeTruthy();
			none.unmount();
		}
	});

	it('chooses its years with a tap, lets them go with a second, a year alone after it', async () => {
		const user = userEvent.setup();
		const first = facet(ARCHIVE);
		await user.click(earlier()!);
		expect(first.onchange).toHaveBeenLastCalledWith(span(now - 40, now - 20));
		first.unmount();
		const chosen = facet(ARCHIVE, span(now - 40, now - 20));
		expect(earlier()!.getAttribute('aria-pressed')).toBe('true');
		expect(years().filter((bar) => bar.getAttribute('aria-pressed') === 'true')).toEqual([]);
		await user.click(earlier()!);
		expect(chosen.onchange).toHaveBeenLastCalledWith(NO_PERIOD);
		await user.click(years()[3]);
		expect(chosen.onchange).toHaveBeenLastCalledWith({ ...yearPeriod(now - 16), period: null });
	});

	it('stands chosen for a year of an old address before the axis, nothing else does', async () => {
		const user = userEvent.setup();
		const { onchange } = facet(ARCHIVE, { ...yearPeriod(now - 35), period: null });
		expect(earlier()!.getAttribute('aria-pressed')).toBe('true');
		expect(years().filter((bar) => bar.getAttribute('aria-pressed') === 'true')).toEqual([]);
		// A year then is that year alone, not the years from the old one to it.
		await user.click(years()[0]);
		expect(onchange).toHaveBeenLastCalledWith({ ...yearPeriod(now - 19), period: null });
		await user.click(earlier()!);
		expect(onchange).toHaveBeenLastCalledWith(span(now - 40, now - 20));
	});

	it('is the first stop of the arrows, before the first year', async () => {
		const user = userEvent.setup();
		facet(ARCHIVE, span(now - 40, now - 20));
		expect(earlier()!.tabIndex).toBe(0);
		years()[0].focus();
		await user.keyboard('{ArrowLeft}');
		expect(document.activeElement).toBe(earlier());
		await user.keyboard('{ArrowLeft}');
		expect(document.activeElement).toBe(earlier());
		await user.keyboard('{ArrowRight}');
		expect(document.activeElement).toBe(years()[0]);
		await user.keyboard('{End}{Home}');
		expect(document.activeElement).toBe(earlier());
	});

	describe('under the handles of a phone', () => {
		/** "Früher" from ten years ago to five, then five years up to this one. */
		const SHORT = [now - 10, ...upToNow(now - 4)];
		/** The track: 500 px, "Früher" 82 px, a gap of 8, then 82 px a year. */
		const middle = (place: number) => (place === 0 ? 41 : 8 + (place + 0.5) * 82);

		function handles(period: { dateFrom: string | null; dateTo: string | null; period: null }) {
			phone.override(true);
			Object.defineProperty(Element.prototype, 'setPointerCapture', {
				configurable: true,
				value: () => {}
			});
			vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(
				DOMRect.fromRect({ x: 0, y: 0, width: 500, height: 44 })
			);
			const { onchange } = facet(SHORT, period);
			return {
				onchange,
				from: screen.getByRole('slider', { name: m.facet_period_from() }),
				to: screen.getByRole('slider', { name: m.facet_period_to() })
			};
		}
		async function drag(handle: HTMLElement, to: number[]) {
			await fireEvent.pointerDown(handle, { pointerId: 1 });
			for (const place of to) {
				await fireEvent.pointerMove(handle, { pointerId: 1, clientX: middle(place) });
			}
			await fireEvent.pointerUp(handle, { pointerId: 1 });
		}

		it('stands at its start, which a tap without a move leaves, the axis after it', async () => {
			const { onchange, from, to } = handles(NO_PERIOD);
			expect(from.getAttribute('aria-valuetext')).toBe(
				m.facet_earlier({ from: String(now - 10), to: String(now - 5) })
			);
			expect(to.getAttribute('aria-valuenow')).toBe(String(now));
			await drag(from, []);
			await drag(to, []);
			expect(onchange).not.toHaveBeenCalled();
			// One place on: the first year of the axis.
			await drag(from, [1]);
			expect(onchange).toHaveBeenLastCalledWith(span(now - 4, now));
		});

		it('means from the oldest year as the start, up to the year before the axis as the end', async () => {
			const year = handles({ ...yearPeriod(now - 2), period: null });
			// Both on one year: a move to "Früher" moves the start.
			await drag(year.from, [0]);
			expect(year.onchange).toHaveBeenLastCalledWith(span(now - 10, now - 2));
			year.from.focus();
			await userEvent.setup().keyboard('{Home}');
			expect(year.onchange).toHaveBeenLastCalledWith(span(now - 10, now - 2));
			cleanup();
			const all = handles(NO_PERIOD);
			await drag(all.to, [3, 0]);
			expect(all.onchange).toHaveBeenLastCalledWith(span(now - 10, now - 5));
		});

		it('keeps the start of an old address while the end moves', async () => {
			const { onchange, from, to } = handles(span(now - 8, now - 2));
			expect(from.getAttribute('aria-valuenow')).toBe(String(now - 5));
			to.focus();
			await userEvent.setup().keyboard('{ArrowLeft}');
			expect(onchange).toHaveBeenLastCalledWith(span(now - 8, now - 3));
		});
	});
});

describe('the handles of a phone', () => {
	const now = new Date().getFullYear();
	/** Five years, from four years ago to this one. */
	const years = [
		{ year: now, count: 3, months: [{ month: `${now}-09`, count: 3 }] },
		{ year: now - 4, count: 1, months: [] }
	];

	/** The handles on a phone, the track 100 px a year wide; `period` as the filters hold it. */
	function handles(period: {
		dateFrom: string | null;
		dateTo: string | null;
		period: null | 'last_year';
	}) {
		phone.override(true);
		// Pointer capture and the size of the bars by hand.
		Object.defineProperty(Element.prototype, 'setPointerCapture', {
			configurable: true,
			value: () => {}
		});
		vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(
			DOMRect.fromRect({ x: 0, y: 0, width: 500, height: 44 })
		);
		const onchange = vi.fn();
		const { unmount } = render(PeriodFacet, {
			years,
			undated: 0,
			period,
			showCounts: true,
			onchange
		});
		return {
			onchange,
			unmount,
			from: screen.getByRole('slider', { name: m.facet_period_from() }),
			to: screen.getByRole('slider', { name: m.facet_period_to() })
		};
	}

	/** A finger on `handle`, moved to the bar of each year of `to` (index from the left), let go. */
	async function drag(handle: HTMLElement, to: number[]) {
		await fireEvent.pointerDown(handle, { pointerId: 1 });
		for (const index of to) {
			await fireEvent.pointerMove(handle, { pointerId: 1, clientX: index * 100 + 50 });
		}
		await fireEvent.pointerUp(handle, { pointerId: 1 });
	}

	it('keeps a quick pick or a month on a tap without a move', async () => {
		const quick = handles({ ...yearPeriod(now - 1), period: 'last_year' });
		await drag(quick.to, []);
		await drag(quick.from, []);
		expect(quick.onchange).not.toHaveBeenCalled();
		quick.unmount();
		const month = handles({ dateFrom: `${now}-09-01`, dateTo: `${now}-09-30`, period: null });
		await drag(month.from, []);
		// Nor a move that comes back to where it started.
		await drag(month.to, [2, 4]);
		expect(month.onchange).not.toHaveBeenCalled();
	});

	it('moves the start or the end of one year, as the finger goes', async () => {
		const { onchange, to } = handles({ ...yearPeriod(now), period: null });
		// Both on this year, at the right end: the one on top goes to the left as the start.
		await drag(to, [2]);
		expect(onchange).toHaveBeenLastCalledWith({
			dateFrom: yearPeriod(now - 2).dateFrom,
			dateTo: yearPeriod(now).dateTo,
			period: null
		});
	});

	it('lets go of the finger once the drag ended', async () => {
		const { onchange, to } = handles({ dateFrom: null, dateTo: null, period: null });
		await drag(to, [3]);
		expect(onchange).toHaveBeenCalledTimes(1);
		// A late cancel or move of that pointer does nothing more.
		await fireEvent.pointerCancel(to, { pointerId: 1 });
		await fireEvent.pointerMove(to, { pointerId: 1, clientX: 50 });
		await fireEvent.pointerUp(to, { pointerId: 1 });
		expect(onchange).toHaveBeenCalledTimes(1);
		expect(to.getAttribute('aria-valuenow')).toBe(String(now));
	});
});

describe('PeriodFacet in the filter bar', () => {
	it('chooses a year, a quick period, or a month of the chosen year', async () => {
		const user = userEvent.setup();
		const { onchange } = panel();
		const period = section(m.facet_period());
		await user.click(within(period).getByRole('button', { name: /^2026/ }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...yearPeriod(2026) });
		await user.click(within(period).getByRole('button', { name: m.facet_this_year() }));
		expect(onchange).toHaveBeenLastCalledWith({
			...NO_FILTERS,
			...yearPeriod(new Date().getFullYear()),
			period: 'this_year'
		});
		expect(within(period).getByText(m.facet_undated({ count: '2' }))).toBeTruthy();
		// No months until a year is chosen.
		for (const year of ['2025', '2026']) {
			expect(within(period).queryByRole('group', { name: m.facet_months({ year }) })).toBeNull();
		}
	});

	it('chooses the years from one to another with a tap on a second year', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
		const period = section(m.facet_period());
		await user.click(within(period).getByRole('button', { name: /^2026/ }));
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...span, period: null });
	});

	it('names whole years as such, and lets them go', async () => {
		const user = userEvent.setup();
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		const { onchange } = panel({ ...NO_FILTERS, ...span });
		const period = section(m.facet_period());
		for (const year of [/^2025/, /^2026/]) {
			expect(within(period).getByRole('button', { name: year }).getAttribute('aria-pressed')).toBe(
				'true'
			);
		}
		const name = m.period_span({ from: '2025', to: '2026' });
		await user.click(within(period).getByRole('button', { name: m.filter_remove({ name }) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, period: null });
	});

	it('shows the months of a chosen year, those without documents disabled', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, ...yearPeriod(2026) });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		const october = within(months).getByRole('button', { name: monthName(9) });
		expect((october as HTMLButtonElement).disabled).toBe(true);
		await user.click(within(months).getByRole('button', { name: monthName(8) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...monthPeriod('2026-09') });
	});

	it('names a month and its count as a tooltip, never as a title of its button', async () => {
		const user = userEvent.setup();
		panel({ ...NO_FILTERS, ...yearPeriod(2026) });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		for (const month of within(months).getAllByRole('button')) {
			expect(month.hasAttribute('title')).toBe(false);
		}
		const september = within(months).getByRole('button', { name: monthName(8) });
		expect(september.hasAttribute('data-tooltip-trigger')).toBe(true);
		expect(await tooltipOf(user, september)).toContain(september.getAttribute('aria-label'));
	});

	it('goes back to the year from a chosen month', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, ...monthPeriod('2026-09') });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		const september = within(months).getByRole('button', { name: monthName(8) });
		expect(september.getAttribute('aria-pressed')).toBe('true');
		await user.click(september);
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...yearPeriod(2026) });
	});

	it('lets a chosen year go', async () => {
		const user = userEvent.setup();
		const { onchange } = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
		const year = within(section(m.facet_period())).getByRole('button', { name: /^2025/ });
		expect(year.getAttribute('aria-pressed')).toBe('true');
		await user.click(year);
		expect(onchange).toHaveBeenLastCalledWith(NO_FILTERS);
	});
});

describe('the bars of the years', () => {
	const years = [{ year: new Date().getFullYear() - 1, count: 3, months: [] }];
	const last = new Date().getFullYear() - 1;
	const span = (count: number) =>
		Array.from({ length: count }, (_, index) => ({
			year: new Date().getFullYear() - index,
			count: index + 1,
			months: []
		}));
	const NO_PERIOD = { dateFrom: null, dateTo: null, period: null };

	it('tells a quick pick from the bar of the same days', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn();
		const props = { years, undated: 0, showCounts: true, onchange };
		// The quick pick: the chip is pressed, the bar of that year is not.
		const { unmount } = render(PeriodFacet, {
			...props,
			period: { ...yearPeriod(last), period: 'last_year' as const }
		});
		const chip = () => screen.getByRole('button', { name: m.facet_last_year() });
		const bar = () => screen.getByRole('button', { name: new RegExp(`^${last}`) });
		expect(chip().getAttribute('aria-pressed')).toBe('true');
		expect(bar().getAttribute('aria-pressed')).toBe('false');
		await user.click(bar());
		expect(onchange).toHaveBeenLastCalledWith({ ...yearPeriod(last), period: null });
		unmount();
		// The bar: the other way round.
		render(PeriodFacet, { ...props, period: { ...yearPeriod(last), period: null } });
		expect(chip().getAttribute('aria-pressed')).toBe('false');
		expect(bar().getAttribute('aria-pressed')).toBe('true');
		await user.click(chip());
		expect(onchange).toHaveBeenLastCalledWith({ ...yearPeriod(last), period: 'last_year' });
	});

	it('stands every year from the oldest to this one in view, one stop for the keyboard', async () => {
		const user = userEvent.setup();
		render(PeriodFacet, {
			years: span(12).filter((_, index) => index !== 3),
			undated: 0,
			period: NO_PERIOD,
			showCounts: true,
			onchange: vi.fn()
		});
		const bars = within(screen.getByRole('group', { name: m.facet_years() })).getAllByRole(
			'button'
		);
		// The year without documents stands too.
		expect(bars).toHaveLength(12);
		const now = new Date().getFullYear();
		expect(bars.filter((bar) => bar.tabIndex === 0).map((bar) => bar.dataset.year)).toEqual([
			String(now)
		]);
		bars[11].focus();
		await user.keyboard('{ArrowLeft}');
		expect(document.activeElement).toBe(bars[10]);
		await user.keyboard('{Home}');
		expect(document.activeElement).toBe(bars[0]);
	});

	it('stands with documents of this year alone, the year named once', () => {
		const now = new Date().getFullYear();
		const props = {
			years: span(1),
			undated: 0,
			period: NO_PERIOD,
			showCounts: true,
			onchange: vi.fn()
		};
		for (const onPhone of [false, true]) {
			phone.override(onPhone);
			try {
				const { unmount } = render(PeriodFacet, props);
				expect(screen.getAllByText(String(now))).toHaveLength(1);
				unmount();
			} finally {
				phone.override(null);
			}
		}
	});

	it('chooses the years with two handles on a phone, every year at both ends', async () => {
		const user = userEvent.setup();
		phone.override(true);
		try {
			const onchange = vi.fn();
			render(PeriodFacet, {
				years: span(5),
				undated: 0,
				period: NO_PERIOD,
				showCounts: true,
				onchange
			});
			const now = new Date().getFullYear();
			const from = screen.getByRole('slider', { name: m.facet_period_from() });
			const to = screen.getByRole('slider', { name: m.facet_period_to() });
			expect([from.getAttribute('aria-valuenow'), to.getAttribute('aria-valuenow')]).toEqual([
				String(now - 4),
				String(now)
			]);
			from.focus();
			await user.keyboard('{ArrowRight}');
			expect(onchange).toHaveBeenLastCalledWith({
				dateFrom: yearPeriod(now - 3).dateFrom,
				dateTo: yearPeriod(now).dateTo,
				period: null
			});
			// No bar to tap: a finger's handles choose.
			expect(
				screen.queryByRole('group', { name: m.facet_years() })?.querySelector('button[data-year]')
			).toBeFalsy();
		} finally {
			phone.override(null);
		}
	});
});
