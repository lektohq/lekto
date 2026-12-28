import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { isOff } from '#lib/testing/greyed.ts';
import { settled } from '#lib/testing/time.ts';

// The real picker, not the stand-in of the other component tests (`tests/setup.ts`).
vi.unmock('#lib/components/DateInput.svelte');
const { default: DateInput } = await import('./DateInput.svelte');
const { default: PeriodInput } = await import('./PeriodInput.svelte');

describe('DateInput', () => {
	it.each([
		['de', ['26', '10', '2026']],
		['en', ['10', '26', '2026']]
	] as const)(
		'shows a day in segments of the UI language (%s), with a calendar beside them',
		(language, expected) => {
			const before = getLocale();
			onTestFinished(() => void setLocale(before, { reload: false }));
			setLocale(language, { reload: false });
			render(DateInput, { value: '2026-10-26', label: 'Document date' });
			const field = screen.getByRole('group', { name: 'Document date' });
			const parts = [...field.querySelectorAll('[data-segment]')]
				.filter((segment) => segment.getAttribute('data-segment') !== 'literal')
				.map((segment) => segment.textContent?.trim())
				.filter(Boolean);
			expect(parts).toEqual(expected);
			expect(screen.getByRole('button')).toBeTruthy();
		}
	);

	it('shows a day in another spelling of the API', () => {
		render(DateInput, { value: '20261026', label: 'Document date' });
		const field = screen.getByRole('group', { name: 'Document date' });
		expect(field.querySelector('[data-segment="day"]')?.textContent?.trim()).toBe('26');
	});

	it('adds hour and minute with granularity minute and writes them back', async () => {
		const onchange = vi.fn();
		render(DateInput, {
			value: '2026-10-26T14:30',
			label: 'Came in',
			granularity: 'minute',
			onchange
		});
		const field = screen.getByRole('group', { name: 'Came in' });
		const hour = field.querySelector<HTMLElement>('[data-segment="hour"]');
		expect(hour).toBeTruthy();
		expect(field.querySelector('[data-segment="minute"]')?.textContent?.trim()).toBe('30');
		hour?.focus();
		await fireEvent.keyDown(hour as HTMLElement, { key: 'ArrowUp' });
		expect(onchange).toHaveBeenLastCalledWith('2026-10-26T15:30');
	});

	it('shows the day picked in the calendar after a segment had the focus', async () => {
		const onchange = vi.fn();
		render(DateInput, { value: '2026-10-26', label: 'Document date', onchange });
		const field = screen.getByRole('group', { name: 'Document date' });
		const day = field.querySelector<HTMLElement>('[data-segment="day"]') as HTMLElement;
		day.focus();
		await fireEvent.focusOut(day);
		await fireEvent.click(screen.getByRole('button'));
		const picked = await waitFor(() => {
			const cell = [...document.querySelectorAll<HTMLElement>('[data-bits-day]')].find(
				(cell) => !cell.hasAttribute('data-outside-month') && cell.textContent?.trim() === '20'
			);
			expect(cell).toBeTruthy();
			return cell as HTMLElement;
		});
		await fireEvent.click(picked);
		expect(onchange).toHaveBeenLastCalledWith('2026-10-20');
		await waitFor(() => expect(day.textContent?.trim()).toBe('20'));
	});

	describe('given another value from outside', () => {
		const part = (name: string) =>
			document.querySelector<HTMLElement>(`[data-segment="${name}"]`) as HTMLElement;
		const shown = () =>
			['year', 'month', 'day'].map((name) => part(name).textContent?.trim()).join('-');

		it('shows it whole after its parts had the focus', async () => {
			const onchange = vi.fn();
			const { rerender } = render(DateInput, {
				value: '2026-03-22',
				label: 'Document date',
				onchange
			});
			for (const name of ['day', 'month', 'year', 'day']) part(name).focus();
			part('day').blur();
			await rerender({ value: '2027-09-30' });
			expect(shown()).toBe('2027-09-30');
			// Nor does the old day come back once the part has the focus again.
			part('day').focus();
			part('day').blur();
			await settled();
			expect(shown()).toBe('2027-09-30');
			expect(new Set(onchange.mock.calls.flat())).toEqual(new Set(['2026-03-22', '2027-09-30']));
		});

		it('shows it whole while one of its parts has the focus', async () => {
			const { rerender } = render(DateInput, { value: '2026-03-22', label: 'Document date' });
			part('day').focus();
			part('month').focus();
			await rerender({ value: '2026-09-30' });
			expect(shown()).toBe('2026-09-30');
		});

		it('leaves a part alone that is being typed', async () => {
			render(DateInput, { value: '2026-10-22', label: 'Document date' });
			part('day').focus();
			await fireEvent.keyDown(part('day'), { key: '3' });
			await settled();
			expect(shown()).toBe('2026-10-3');
			await fireEvent.keyDown(part('day'), { key: '1' });
			expect(shown()).toBe('2026-10-31');
		});
	});

	it('stands in no label in a period: a browser passes a click in it on to the calendar', async () => {
		render(PeriodInput, { value: { start: '2026-03-02', end: '2026-03-22' } });
		for (const name of [m.field_period_from(), m.field_period_to()]) {
			const field = screen.getByRole('group', { name });
			await fireEvent.click(screen.getByText(name));
			await fireEvent.click(field.querySelector('[data-segment="day"]')!);
			expect(within(field).getByRole('button').getAttribute('aria-expanded')).toBe('false');
		}
	});

	it('offers no day before the earliest one in the calendar', async () => {
		render(DateInput, { value: '2026-10-26', min: '2026-10-10', label: 'Due' });
		await fireEvent.click(screen.getByRole('button'));
		const day = async (number: string) =>
			waitFor(() => {
				const cell = [...document.querySelectorAll<HTMLElement>('[data-bits-day]')].find(
					(each) => !each.hasAttribute('data-outside-month') && each.textContent?.trim() === number
				);
				expect(cell).toBeTruthy();
				return cell as HTMLElement;
			});
		expect((await day('9')).getAttribute('aria-disabled')).toBe('true');
		expect((await day('10')).getAttribute('aria-disabled')).not.toBe('true');
	});

	it('names its parts, its calendar and the month buttons in the UI’s words', async () => {
		render(DateInput, { value: '', label: 'Geburtsdatum' });
		const field = screen.getByRole('group', { name: 'Geburtsdatum' });
		const part = (name: string) => field.querySelector<HTMLElement>(`[data-segment="${name}"]`)!;
		expect(part('day').getAttribute('aria-label')).toBe(m.date_part_day());
		expect(part('month').getAttribute('aria-label')).toBe(m.date_part_month());
		expect(part('year').getAttribute('aria-label')).toBe(m.date_part_year());
		expect(part('day').getAttribute('aria-valuetext')).toBe(m.date_part_empty());
		expect(field.innerHTML).not.toMatch(/"(?:day|month|year), "|Empty/);

		await fireEvent.click(screen.getByRole('button', { name: m.date_pick() }));
		await waitFor(() =>
			expect(screen.getByRole('button', { name: m.date_previous_month() })).toBeTruthy()
		);
		expect(screen.getByRole('button', { name: m.date_next_month() })).toBeTruthy();
		expect(screen.queryByRole('button', { name: 'Previous' })).toBeNull();
		expect(screen.queryByRole('button', { name: 'Next' })).toBeNull();
		// The calendar is named after the field, not "Event".
		const calendar = document.querySelector('[data-calendar-root]');
		expect(calendar?.getAttribute('aria-label') ?? '').not.toMatch(/Event/);
		expect(document.body.innerHTML).not.toMatch(/aria-label="Event\b/);
		expect(document.body.innerHTML).toMatch(/Geburtsdatum,? [^"<]*\d{4}/);
		// The calendar's head is no second banner of the page.
		expect(screen.queryByRole('banner')).toBeNull();
	});

	it('writes a typed part as its number, not as empty', () => {
		render(DateInput, { value: '2026-10-26', label: 'Geburtsdatum' });
		const day = document.querySelector<HTMLElement>('[data-segment="day"]')!;
		expect(day.getAttribute('aria-valuetext')).toBe('26');
		expect(day.className).not.toContain('text-muted-foreground');
	});

	describe('a date typed in part', () => {
		const part = (name: string) =>
			document.querySelector<HTMLElement>(`[data-segment="${name}"]`) as HTMLElement;
		async function type(name: string, keys: string[]) {
			part(name).focus();
			for (const key of keys) await fireEvent.keyDown(part(name), { key });
		}
		const typed = () => screen.queryByText(m.date_partial());

		it('is told apart from none, and is one once it is whole', async () => {
			const onchange = vi.fn();
			const onunreadable = vi.fn();
			render(DateInput, { value: '', label: 'Due', onchange, onunreadable });
			expect(onunreadable).toHaveBeenLastCalledWith(false);
			await type('day', ['2', '6']);
			await waitFor(() => expect(onunreadable).toHaveBeenLastCalledWith(true));
			await type('month', ['1', '0']);
			expect(onunreadable).toHaveBeenLastCalledWith(true);
			expect(onchange).not.toHaveBeenCalledWith(expect.stringMatching(/\d/));
			await type('year', ['2', '0', '2', '6']);
			await waitFor(() => expect(onunreadable).toHaveBeenLastCalledWith(false));
			expect(onchange).toHaveBeenLastCalledWith('2026-10-26');
		});

		it('is what a stored date becomes when one part is taken out, and none once all are', async () => {
			const onchange = vi.fn();
			const onunreadable = vi.fn();
			render(DateInput, { value: '2026-10-26', label: 'Due', onchange, onunreadable });
			expect(onunreadable).toHaveBeenLastCalledWith(false);
			const clear = async (name: string) => {
				for (let times = 0; /\d/.test(part(name).textContent ?? '') && times < 5; times += 1) {
					await type(name, ['Backspace']);
				}
			};
			await clear('year');
			expect(onchange).toHaveBeenLastCalledWith('');
			await waitFor(() => expect(onunreadable).toHaveBeenLastCalledWith(true));
			await clear('month');
			await clear('day');
			await waitFor(() => expect(onunreadable).toHaveBeenLastCalledWith(false));
		});

		it('holds up nobody once the field is gone (its row taken out of a rule)', async () => {
			const onunreadable = vi.fn();
			const { unmount } = render(DateInput, { value: '', label: 'Due', onunreadable });
			await type('day', ['2', '6']);
			await waitFor(() => expect(onunreadable).toHaveBeenLastCalledWith(true));
			unmount();
			expect(onunreadable).toHaveBeenLastCalledWith(false);
		});

		it('is no error while the person picks a day in the calendar', async () => {
			render(DateInput, { value: '', label: 'Due' });
			await type('day', ['2', '6']);
			await fireEvent.click(screen.getByRole('button', { name: m.date_pick() }));
			await waitFor(() => expect(document.querySelector('[data-bits-day]')).toBeTruthy());
			await fireEvent.focusOut(part('day'), { relatedTarget: document.body });
			await settled();
			expect(typed()).toBeNull();
			// Closed without a day, the focus is back at its button; then the field is left like that.
			await fireEvent.keyDown(document.querySelector('[data-bits-day]')!, { key: 'Escape' });
			await waitFor(() => expect(document.querySelector('[data-bits-day]')).toBeNull());
			expect(typed()).toBeNull();
			(document.activeElement as HTMLElement).blur();
			await waitFor(() => expect(typed()).not.toBeNull());
		});

		it('is an error of the field once it is left', async () => {
			render(DateInput, { value: '', label: 'Due', describedby: 'hint' });
			const field = screen.getByRole('group', { name: 'Due' });
			await type('day', ['2', '6']);
			await fireEvent.focusIn(part('day'));
			// While it is typed it is no error, nor on the way to the next part.
			await fireEvent.focusOut(part('day'), { relatedTarget: part('month') });
			expect(typed()).toBeNull();
			expect(field.getAttribute('aria-describedby')).toBe('hint');
			await fireEvent.focusOut(part('month'), { relatedTarget: document.body });
			expect(typed()?.getAttribute('role')).toBe('alert');
			expect(field.getAttribute('aria-invalid')).toBe('true');
			expect(field.getAttribute('aria-describedby')).toBe(`hint ${typed()?.id}`);
			// It stays while the rest is typed.
			await fireEvent.focusIn(part('month'));
			await type('month', ['1', '0']);
			expect(typed()).not.toBeNull();
			await type('year', ['2', '0', '2', '6']);
			await waitFor(() => expect(typed()).toBeNull());
			expect(field.getAttribute('aria-invalid')).toBeNull();
		});

		it('is no error while the person looks something up in another window', async () => {
			render(DateInput, { value: '', label: 'Due' });
			await type('day', ['2', '6']);
			// The window loses the focus, the part keeps it.
			const at = document.activeElement as HTMLElement;
			expect(at.dataset.segment).toBeTruthy();
			await fireEvent.focusOut(at);
			await settled();
			expect(typed()).toBeNull();
			at.blur();
			await waitFor(() => expect(typed()).not.toBeNull());
		});
	});

	it('takes nothing while it is off, and names its error to a screen reader', async () => {
		render(DateInput, {
			value: '2026-10-26',
			label: 'Due',
			disabled: true,
			invalid: true,
			describedby: 'hint'
		});
		const field = screen.getByRole('group', { name: 'Due' });
		expect(field.getAttribute('aria-invalid')).toBe('true');
		expect(field.getAttribute('aria-describedby')).toBe('hint');
		const day = field.querySelector<HTMLElement>('[data-segment="day"]')!;
		expect(day.getAttribute('aria-disabled')).toBe('true');
		await fireEvent.keyDown(day, { key: 'ArrowUp' });
		expect(day.textContent?.trim()).toBe('26');
		// Its calendar does not open either.
		const calendar = screen.getByRole('button', { name: m.date_pick() });
		expect(isOff(calendar)).toBe(true);
		await fireEvent.click(calendar);
		await settled();
		expect(document.querySelector('[data-bits-day]')).toBeNull();
	});

	it('stays empty without a day', () => {
		render(DateInput, { value: '', label: 'Due' });
		const field = screen.getByRole('group', { name: 'Due' });
		expect(field.textContent).not.toMatch(/\d/);
	});
});
