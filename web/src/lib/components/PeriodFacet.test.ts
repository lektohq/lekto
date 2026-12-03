import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { yearPeriod } from '#lib/filters.ts';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { QUICK_PICKS } from '#lib/period-label.ts';
import { phone } from '#lib/phone.svelte.ts';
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
