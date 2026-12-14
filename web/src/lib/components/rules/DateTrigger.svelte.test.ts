// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { formatDate } from '#lib/i18n.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { listedOf } from '#lib/testing/documents.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { newDate } from '#lib/rules/model.ts';
import { describeDate } from '#lib/rules/describe.ts';
import DateTrigger from './DateTrigger.svelte';

const lookup = lookupOf({
	fields: [
		fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' }),
		fieldOf({ id: 'term', name: 'Laufzeit', key: 'laufzeit', data_type: 'period' }),
		fieldOf({ id: 'note', name: 'Notiz', key: 'notiz', data_type: 'text' })
	]
});

const contract = listedOf({
	title: 'Stromvertrag Stadtwerke',
	fields: { due: '2027-03-31', term: { start: '2026-04-01', end: '2028-03-31' } }
});

function serve(item = contract) {
	const api = fakeApi({
		'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Europe/Berlin' }),
		'GET /api/v1/documents': () => ({ items: [item], next_cursor: null })
	});
	vi.stubGlobal('fetch', api);
	return api;
}

beforeEach(() => {
	vi.useFakeTimers({ toFake: ['Date'] });
	vi.setSystemTime(new Date('2026-12-13T10:00:00'));
});

afterEach(() => {
	vi.useRealTimers();
});

describe('the trigger date in the rule builder', () => {
	it('offers the dates of a document, each date field and the start and end of a period', async () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup });
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		await user.click(screen.getByRole('combobox', { name: m.rule_date_base() }));
		const list = await waitFor(() => {
			const found = document.querySelector<HTMLElement>('[role="listbox"]');
			expect(found).not.toBeNull();
			return found!;
		});
		const options = [...list.querySelectorAll('[data-select-item]')].map((item) =>
			item.getAttribute('data-label')
		);
		expect(options).toEqual([
			m.rule_date_base_document_date(),
			m.rule_date_base_added(),
			'Kündbar bis',
			m.rule_date_base_start({ field: 'Laufzeit' }),
			m.rule_date_base_end({ field: 'Laufzeit' })
		]);
	});

	it('says when it runs, and what the next document whose date comes reaches', async () => {
		const api = serve();
		const date = { ...newDate(), base: 'field' as const, fieldId: 'due' };
		render(DateTrigger, { date, lookup, spaceId: 's1' });
		const status = screen.getByRole('status');
		await waitFor(() =>
			expect(status.textContent).toContain(
				m.rule_date_runs({
					when: describeDate(date, lookup),
					time: '07:00',
					zone: 'Europe/Berlin'
				})
			)
		);
		await waitFor(() =>
			expect(status.textContent).toContain(
				m.rule_date_sample({
					title: 'Stromvertrag Stadtwerke',
					base: 'Kündbar bis',
					day: formatDate('2027-03-31'),
					reached: formatDate('2027-03-17')
				})
			)
		);
		expect(calls(api)).toContain(
			'GET /api/v1/documents?space_id=s1&limit=1&sort=field&sort_field_id=due&field_id=due&field_from=2026-12-13'
		);
	});

	it('says that the day of the next document has passed already', async () => {
		serve(listedOf({ title: 'Mietvertrag', fields: { due: '2026-12-20' } }));
		const date = { ...newDate(), base: 'field' as const, fieldId: 'due' };
		render(DateTrigger, { date, lookup });
		// Fourteen days before the 20th was the 6th, and today is the 13th.
		await waitFor(() =>
			expect(screen.getByRole('status').textContent).toContain(
				m.rule_date_sample_passed({
					title: 'Mietvertrag',
					base: 'Kündbar bis',
					day: formatDate('2026-12-20'),
					reached: formatDate('2026-12-06')
				})
			)
		);
	});

	it('takes the start or the end of a period as the date, and the size of the shift typed', async () => {
		serve();
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const date = $state(newDate());
		render(DateTrigger, { date, lookup });
		const choose = async (label: string) => {
			await user.click(screen.getByRole('combobox', { name: m.rule_date_base() }));
			await user.click(
				await waitFor(() => {
					const found = [...document.querySelectorAll<HTMLElement>('[data-select-item]')].find(
						(item) => item.getAttribute('data-label') === label
					);
					expect(found).toBeDefined();
					return found!;
				})
			);
		};
		await choose(m.rule_date_base_end({ field: 'Laufzeit' }));
		expect(date).toMatchObject({ base: 'field', fieldId: 'term', bound: 'end' });
		await choose(m.rule_date_base_start({ field: 'Laufzeit' }));
		expect(date).toMatchObject({ fieldId: 'term', bound: 'start' });
		await choose('Kündbar bis');
		expect(date).toMatchObject({ fieldId: 'due', bound: null });
		const count = screen.getByLabelText(m.rule_date_count());
		await user.clear(count);
		await user.type(count, '30');
		expect(date.count).toBe(30);
	});

	it('shows the error beside the trigger', () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup, error: 'The shift is too large.' });
		expect(screen.getByText('The shift is too large.')).toBeTruthy();
	});

	it('changes the shift and the end, and hides the size on the day itself', async () => {
		serve();
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		const date = $state(newDate());
		render(DateTrigger, { date, lookup });
		await user.click(screen.getByRole('button', { name: m.rule_date_after_label() }));
		await user.click(screen.getByRole('button', { name: m.rule_date_unit_months() }));
		await user.click(screen.getByRole('button', { name: m.rule_date_end_quarter() }));
		expect(date).toMatchObject({ direction: 'after', unit: 'months', endOf: 'quarter' });
		await user.click(screen.getByRole('button', { name: m.rule_date_on_day() }));
		expect(screen.queryByLabelText(m.rule_date_count())).toBeNull();
		expect(date).toMatchObject({ direction: 'on', count: 14 });
	});
});

describe('the error of the trigger date', () => {
	const marked = (name: string, role: 'combobox' | 'spinbutton') =>
		screen.getByRole(role, { name }).getAttribute('aria-invalid');

	it('marks the number when the shift is wrong, even with a field as the base', () => {
		serve();
		const date = { ...newDate(), base: 'field' as const, fieldId: 'due', count: 0 };
		render(DateTrigger, { date, lookup, error: 'wrong', fault: 'shift' });
		expect(marked(m.rule_date_count(), 'spinbutton')).toBe('true');
		expect(marked(m.rule_date_base(), 'combobox')).not.toBe('true');
	});

	it('marks the date chosen when it is the date that is wrong', () => {
		serve();
		const date = { ...newDate(), base: 'field' as const, fieldId: 'note' };
		render(DateTrigger, { date, lookup, error: 'wrong', fault: 'field' });
		expect(marked(m.rule_date_base(), 'combobox')).toBe('true');
		expect(marked(m.rule_date_count(), 'spinbutton')).not.toBe('true');
	});

	it('marks nothing without an error', () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup, fault: 'shift' });
		expect(marked(m.rule_date_count(), 'spinbutton')).not.toBe('true');
		expect(marked(m.rule_date_base(), 'combobox')).not.toBe('true');
	});
});
