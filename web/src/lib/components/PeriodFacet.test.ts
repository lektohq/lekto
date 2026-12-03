import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { monthPeriod, NO_FILTERS, yearPeriod } from '#lib/filters.ts';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { QUICK_PICKS } from '#lib/period-label.ts';
import { phone } from '#lib/phone.svelte.ts';
import { monthName, panel, section } from '#lib/testing/filter-bar.ts';
import PeriodFacet from './PeriodFacet.svelte';

afterEach(() => {
	vi.useRealTimers();
	vi.restoreAllMocks();
	phone.override(null);
});

describe('PeriodFacet', () => {
	it('picks "last year" by the day it is clicked, not the day it opened (WC-K20)', async () => {
		vi.useFakeTimers({ toFake: ['Date'] });
		vi.setSystemTime(new Date(2026, 11, 31, 23, 59));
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

describe('the name of a year (WF-16)', () => {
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
		await user.hover(bar);
		await waitFor(() =>
			expect(
				document.querySelector('[data-slot="tooltip-content"]:not([data-state="closed"])')
					?.textContent
			).toContain(label)
		);
	});
});

describe('the axis of the years (WF-04)', () => {
	const now = new Date().getFullYear();
	const years = (count: number) =>
		Array.from({ length: count }, (_, index) => ({ year: now - index, count: 1, months: [] }));
	const bars = () =>
		screen
			.getByRole('group', { name: m.facet_years() })
			.querySelectorAll<HTMLButtonElement>('button[data-year]');

	it('spans the whole archive, whatever the choice holds', async () => {
		const props = {
			archive: years(30).map((year) => year.year),
			undated: 0,
			period: { dateFrom: null, dateTo: null, period: null },
			showCounts: true,
			onchange: vi.fn()
		};
		const { rerender } = render(PeriodFacet, { ...props, years: years(30) });
		expect(bars()).toHaveLength(30);
		// Another filter leaves documents of two years: the bars stay where they stand, the
		// years without documents in the choice a line.
		await rerender({ years: years(2) });
		expect(bars()).toHaveLength(30);
		expect(bars()[0].dataset.year).toBe(String(now - 29));
		expect(bars()[0].querySelector('span')?.getAttribute('style')).toContain('height: 2px');
	});
});

describe('the handles of a phone (WF-03)', () => {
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
		// jsdom captures no pointer and measures nothing.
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
		const onchange = panel();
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
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
		const period = section(m.facet_period());
		await user.click(within(period).getByRole('button', { name: /^2026/ }));
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...span, period: null });
	});

	it('names whole years as such, and lets them go', async () => {
		const user = userEvent.setup();
		const span = { dateFrom: yearPeriod(2025).dateFrom, dateTo: yearPeriod(2026).dateTo };
		const onchange = panel({ ...NO_FILTERS, ...span });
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
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2026) });
		const months = within(section(m.facet_period())).getByRole('group', {
			name: m.facet_months({ year: '2026' })
		});
		const october = within(months).getByRole('button', { name: monthName(9) });
		expect((october as HTMLButtonElement).disabled).toBe(true);
		await user.click(within(months).getByRole('button', { name: monthName(8) }));
		expect(onchange).toHaveBeenLastCalledWith({ ...NO_FILTERS, ...monthPeriod('2026-09') });
	});

	it('goes back to the year from a chosen month', async () => {
		const user = userEvent.setup();
		const onchange = panel({ ...NO_FILTERS, ...monthPeriod('2026-09') });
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
		const onchange = panel({ ...NO_FILTERS, ...yearPeriod(2025) });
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

	it('tells a quick pick from the bar of the same days (WG-03)', async () => {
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
