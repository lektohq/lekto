// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { formatDate } from '#lib/i18n.ts';
import { fakeApi, problem, recording, type Sent } from '#lib/testing/api.ts';
import { settled } from '#lib/testing/time.ts';
import { fieldOf, lookupOf } from '#lib/testing/master-data.ts';
import { newDate, type DateNode } from '#lib/rules/model.ts';
import { dateBaseLabel, describeDate } from '#lib/rules/describe.ts';
import DateTrigger from './DateTrigger.svelte';

type Sample = components['schemas']['RuleDateSampleOut'];

const lookup = lookupOf({
	fields: [
		fieldOf({ id: 'due', name: 'Kündbar bis', key: 'kuendbar_bis', data_type: 'date' }),
		fieldOf({ id: 'term', name: 'Laufzeit', key: 'laufzeit', data_type: 'period' }),
		fieldOf({ id: 'note', name: 'Notiz', key: 'notiz', data_type: 'text' })
	]
});

const contract: Sample = {
	document_id: 'd1',
	title: 'Stromvertrag Stadtwerke',
	day: '2027-03-31',
	reached: '2027-03-17',
	passed: false
};

/** The API, which answers `sample` about the trigger (by the trigger asked about, where a
 * function); what the component asked about it. */
function serve(sample: Sample | null | ((date: { base: string }) => Sample | null) = contract) {
	const sent: Sent[] = [];
	const api = fakeApi(
		recording(
			{
				'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Europe/Berlin' }),
				'POST /api/v1/rules/dates/sample': async (request) =>
					typeof sample === 'function' ? sample((await request.json()).date) : sample
			},
			sent
		)
	);
	vi.stubGlobal('fetch', api);
	return () => sent.filter((request) => request.path === '/api/v1/rules/dates/sample');
}

beforeEach(() => {
	vi.useFakeTimers({ toFake: ['Date'] });
	vi.setSystemTime(new Date('2026-12-13T10:00:00'));
});

afterEach(() => {
	vi.useRealTimers();
});

describe('the trigger date in the rule builder', () => {
	/** The bases the open choice of the date offers. */
	async function bases(): Promise<(string | null)[]> {
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		await user.click(screen.getByRole('combobox', { name: m.rule_date_base() }));
		const list = await waitFor(() => {
			const found = document.querySelector<HTMLElement>('[role="listbox"]');
			expect(found).not.toBeNull();
			return found!;
		});
		return [...list.querySelectorAll('[data-select-item]')].map((item) =>
			item.getAttribute('data-label')
		);
	}

	it('offers the dates of a document, each date field and the start and end of a period', async () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup });
		expect(await bases()).toEqual([
			m.rule_date_base_document_date(),
			m.rule_date_base_added(),
			m.rule_date_base_resubmission(),
			m.rule_date_base_retention(),
			'Kündbar bis',
			m.rule_date_base_start({ field: 'Laufzeit' }),
			m.rule_date_base_end({ field: 'Laufzeit' })
		]);
	});

	it('offers the day the rule runs for the step that sets the resubmission only, and takes it', async () => {
		serve();
		const date = $state(newDate());
		render(DateTrigger, { date, lookup, purpose: 'resubmission' });
		expect(await bases()).toContain(m.rule_date_base_run_day());
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		await user.click(
			await waitFor(() => {
				const found = [...document.querySelectorAll<HTMLElement>('[data-select-item]')].find(
					(item) => item.getAttribute('data-label') === m.rule_date_base_run_day()
				);
				expect(found).toBeDefined();
				return found!;
			})
		);
		expect(date).toMatchObject({ base: 'run_day', fieldId: null, bound: null });
	});

	it('offers no day the rule runs for the trigger of a rule', async () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup });
		expect(await bases()).not.toContain(m.rule_date_base_run_day());
	});

	it('counts a retention period from the document date, the day it came in or a date field, said in words alone', async () => {
		const asked = serve();
		const date: DateNode = {
			...newDate(),
			direction: 'after',
			count: 10,
			unit: 'years',
			endOf: 'year'
		};
		render(DateTrigger, { date, lookup, purpose: 'retention' });
		expect(
			screen.getByText(m.retention_period_line({ when: describeDate(date, lookup) }))
		).toBeTruthy();
		expect(await bases()).toEqual([
			m.rule_date_base_document_date(),
			m.rule_date_base_added(),
			'Kündbar bis',
			m.rule_date_base_start({ field: 'Laufzeit' }),
			m.rule_date_base_end({ field: 'Laufzeit' })
		]);
		await settled();
		expect(asked()).toEqual([]);
		expect(screen.queryByText(m.rule_date_hint())).toBeNull();
	});

	it('says when it runs, and the document whose day comes next as the server counts it', async () => {
		const asked = serve();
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
		// The trigger as the builder holds it, not saved yet, and the space of the rule.
		expect(asked().map((request) => request.body)).toEqual([
			{
				date: {
					base: 'field',
					field_id: 'due',
					bound: null,
					shift: { count: -14, unit: 'days' },
					end_of: null
				},
				space_id: 's1'
			}
		]);
	});

	it('shows the day the server counts, not one of its own', async () => {
		// A document that came in at 00:30 in the zone of `TZ`, the 1st still in UTC.
		serve({ ...contract, title: 'Spät', day: '2026-12-02', reached: '2026-12-09' });
		const date = { ...newDate(), base: 'added' as const, direction: 'after' as const, count: 7 };
		render(DateTrigger, { date, lookup });
		await waitFor(() =>
			expect(screen.getByRole('status').textContent).toContain(
				m.rule_date_sample({
					title: 'Spät',
					base: dateBaseLabel(date, lookup),
					day: formatDate('2026-12-02'),
					reached: formatDate('2026-12-09')
				})
			)
		);
	});

	it("says that the day has passed when no document's day comes", async () => {
		serve({
			...contract,
			title: 'Mietvertrag',
			day: '2026-12-20',
			reached: '2026-12-06',
			passed: true
		});
		const date = { ...newDate(), base: 'field' as const, fieldId: 'due' };
		render(DateTrigger, { date, lookup });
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
		// It says the day has passed, and promises nothing about the dry run.
		expect(screen.getByRole('status').textContent).not.toMatch(/dry run|Probelauf/i);
	});

	it('names no document where none has the date, and asks only once the date is chosen', async () => {
		const asked = serve((date) => (date.base === 'field' ? contract : null));
		const date = $state<DateNode>({ ...newDate(), base: 'field', fieldId: null });
		render(DateTrigger, { date, lookup });
		const status = screen.getByRole('status');
		await waitFor(() => expect(status.textContent).toContain('07:00'));
		expect(asked()).toEqual([]);
		date.fieldId = 'due';
		await waitFor(() => expect(status.textContent).toContain('Stromvertrag Stadtwerke'));
		date.base = 'document_date';
		date.fieldId = null;
		await waitFor(() => expect(asked()).toHaveLength(2));
		await waitFor(() => expect(status.textContent).not.toContain('Stromvertrag Stadtwerke'));
	});

	it('drops the document of a trigger changed since', async () => {
		const asked = serve();
		const date = $state({ ...newDate(), base: 'field' as const, fieldId: 'due' });
		render(DateTrigger, { date, lookup });
		const status = screen.getByRole('status');
		await waitFor(() => expect(status.textContent).toContain('Stromvertrag Stadtwerke'));
		date.count = 0;
		await waitFor(() => expect(status.textContent).not.toContain('Stromvertrag Stadtwerke'));
		expect(asked()).toHaveLength(1);
	});

	/** The API, which answers the first ask only when `release` is called, the later ones at
	 * once with `later` (an answer, or null for an error). */
	function serveLate(later: Sample | null) {
		let release: (answer: Sample | Response) => void = () => {};
		let asks = 0;
		const api = fakeApi({
			'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Europe/Berlin' }),
			'POST /api/v1/rules/dates/sample': () => {
				asks++;
				if (asks > 1) return later ?? problem(500);
				return new Promise<Sample | Response>((resolve) => (release = resolve));
			}
		});
		vi.stubGlobal('fetch', api);
		return { release: (answer: Sample | Response) => release(answer), asks: () => asks };
	}

	it('drops the late answer for a trigger changed since', async () => {
		const { release, asks } = serveLate({ ...contract, title: 'Neuer Vertrag' });
		const date = $state({ ...newDate(), base: 'field' as const, fieldId: 'due' });
		render(DateTrigger, { date, lookup });
		const status = screen.getByRole('status');
		await waitFor(() => expect(asks()).toBe(1));
		date.count = 7;
		await waitFor(() => expect(status.textContent).toContain('Neuer Vertrag'));
		release({ ...contract, title: 'Alter Vertrag' });
		await settled();
		expect(status.textContent).toContain('Neuer Vertrag');
		expect(status.textContent).not.toContain('Alter Vertrag');
	});

	it('drops the late error for a trigger changed since', async () => {
		const { release, asks } = serveLate({ ...contract, title: 'Neuer Vertrag' });
		const date = $state({ ...newDate(), base: 'field' as const, fieldId: 'due' });
		render(DateTrigger, { date, lookup });
		const status = screen.getByRole('status');
		await waitFor(() => expect(asks()).toBe(1));
		date.count = 7;
		await waitFor(() => expect(status.textContent).toContain('Neuer Vertrag'));
		release(problem(500));
		await settled();
		expect(status.textContent).toContain('Neuer Vertrag');
	});

	it('drops the document of an earlier ask when the next one fails', async () => {
		let failing = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/rules/dates': () => ({ time: '07:00', time_zone: 'Europe/Berlin' }),
				'POST /api/v1/rules/dates/sample': () => (failing ? problem(500) : contract)
			})
		);
		const date = $state({ ...newDate(), base: 'field' as const, fieldId: 'due' });
		render(DateTrigger, { date, lookup });
		const status = screen.getByRole('status');
		await waitFor(() => expect(status.textContent).toContain('Stromvertrag Stadtwerke'));
		failing = true;
		date.count = 7;
		await waitFor(() => expect(status.textContent).not.toContain('Stromvertrag Stadtwerke'));
		// It still says when the rule runs.
		expect(status.textContent).toContain('07:00');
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

	it('is described by the error beside it, one id for each trigger on the page', () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup, error: 'first wrong' });
		render(DateTrigger, { date: newDate(), lookup, error: 'second wrong' });
		const ids = ['first wrong', 'second wrong'].map((text) => screen.getByText(text).id);
		expect(ids[0]).toBeTruthy();
		expect(new Set(ids).size).toBe(2);
		const described = screen
			.getAllByRole('combobox', { name: m.rule_date_base() })
			.map((box) => box.getAttribute('aria-describedby'));
		expect(described).toEqual(ids);
	});

	it('leaves the error to the step that shows it, and points at it', () => {
		serve();
		render(DateTrigger, {
			date: newDate(),
			lookup,
			error: 'at the step',
			errorId: 'action-error-x'
		});
		expect(screen.queryByText('at the step')).toBeNull();
		expect(
			screen.getByRole('combobox', { name: m.rule_date_base() }).getAttribute('aria-describedby')
		).toBe('action-error-x');
	});

	it('marks nothing without an error', () => {
		serve();
		render(DateTrigger, { date: newDate(), lookup, fault: 'shift' });
		expect(marked(m.rule_date_count(), 'spinbutton')).not.toBe('true');
		expect(marked(m.rule_date_base(), 'combobox')).not.toBe('true');
	});
});
