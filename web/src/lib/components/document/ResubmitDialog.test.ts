import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { isoDayLocal } from '#lib/dates.ts';
import { quoted } from '#lib/i18n.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { presetDay, weekdayDate } from '#lib/resubmission.ts';
import ResubmitDialog from './ResubmitDialog.svelte';

beforeEach(() => {
	vi.stubGlobal(
		'fetch',
		fakeApi({ 'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }) })
	);
});

function open(props: Partial<Parameters<typeof ResubmitDialog>[1]> = {}) {
	const action = vi.fn(async () => {});
	render(ResubmitDialog, {
		open: true,
		title: m.document_resubmit(),
		submitLabel: m.document_resubmit(),
		action,
		...props
	});
	return action;
}

describe('ResubmitDialog', () => {
	it('starts in a week, says the day with the time of the run, and keeps the note it was given', async () => {
		const action = open({ note: 'Zahlung prüfen', rules: [{ id: 'r', name: 'Wiedervorlage' }] });
		const day = presetDay('week', new Date());
		expect(
			await screen.findByText(
				m.resubmit_on_run({ day: weekdayDate(day), time: '06:00', zone: 'Europe/Berlin' })
			)
		).toBeTruthy();
		expect(screen.getByRole('button', { name: m.resubmit_week() }).ariaPressed).toBe('true');
		expect(screen.getByText(m.resubmit_rules({ rules: quoted('Wiedervorlage') }))).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await vi.waitFor(() => expect(action).toHaveBeenCalledWith(day, 'Zahlung prüfen'));
	});

	it('takes a day of one’s own, never one before today', async () => {
		const action = open();
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_date() }));
		const input = screen.getByLabelText(m.resubmit_day());
		const yesterday = new Date();
		yesterday.setDate(yesterday.getDate() - 1);
		await fireEvent.input(input, { target: { value: isoDayLocal(yesterday) } });
		const submit = screen.getByRole('button', { name: m.document_resubmit() });
		expect(input.getAttribute('aria-invalid')).toBe('true');
		expect(input.getAttribute('aria-describedby')).toBeTruthy();
		await fireEvent.input(input, { target: { value: '2999-12-31' } });
		await userEvent.click(submit);
		await vi.waitFor(() => expect(action).toHaveBeenCalledWith('2999-12-31', ''));
	});

	it('says that nothing happens on the day without a rule, with the way to one', async () => {
		open({ rules: [], ruleHref: '/ui/rules/new?for=resubmission' });
		expect(screen.getByText(m.resubmit_no_rule(), { exact: false })).toBeTruthy();
		expect(screen.getByRole('link', { name: m.resubmit_create_rule() }).getAttribute('href')).toBe(
			'/ui/rules/new?for=resubmission'
		);
	});

	it('says for many documents that it replaces what each has, and names no rule', () => {
		open({ many: 3 });
		expect(screen.getByText(m.resubmit_many())).toBeTruthy();
		expect(screen.queryByText(m.resubmit_no_rule(), { exact: false })).toBeNull();
	});
});
