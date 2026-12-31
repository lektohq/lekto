import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { isoDayUtc, utcDay, DAY_MS } from '#lib/dates.ts';
import { formatNumber, quoted } from '#lib/i18n.ts';
import { fakeApi, recording, type Sent, ruleDates } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { m } from '#lib/paraglide/messages.js';
import { MAX_NOTE, presetDay, weekdayDate } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { settled, fixedDate, FAR_EAST } from '#lib/testing/time.ts';
import ResubmitDialog from './ResubmitDialog.svelte';

beforeEach(() => {
	vi.stubGlobal('fetch', fakeApi(ruleDates()));
});

/** What the field's description says. */
function said(input: HTMLElement): string {
	const id = input.getAttribute('aria-describedby') ?? '';
	return document.getElementById(id)?.textContent?.trim() ?? '';
}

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
		const day = presetDay('week', serverDay.today());
		expect(
			await screen.findByText(
				m.resubmit_on_run({ day: weekdayDate(day), time: '06:00', zone: 'Europe/Berlin' })
			)
		).toBeTruthy();
		expect(screen.getByRole('button', { name: m.resubmit_week() }).ariaPressed).toBe('true');
		expect(screen.getByText(m.resubmit_rules({ rules: quoted('Wiedervorlage') }))).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(action).toHaveBeenCalledWith(day, 'Zahlung prüfen'));
	});

	it('keeps the day the document has while only the note is changed, and starts anew from a past one', async () => {
		const action = open({ day: '2999-03-15', note: 'Kündigen' });
		expect(screen.getByLabelText(m.resubmit_day())).toHaveProperty('value', '2999-03-15');
		await userEvent.type(screen.getByLabelText(m.resubmit_note()), ' zum Quartal');
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(action).toHaveBeenCalledWith('2999-03-15', 'Kündigen zum Quartal'));
		cleanup();
		open({ day: '2020-03-15' });
		expect(screen.getByRole('button', { name: m.resubmit_week() }).ariaPressed).toBe('true');
	});

	it('starts anew each time it opens, and sends the note without the blanks around it', async () => {
		const action = vi.fn(async () => {});
		const given = { title: m.document_resubmit(), submitLabel: m.document_resubmit(), action };
		const { rerender } = render(ResubmitDialog, { ...given, open: true });
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_tomorrow() }));
		await userEvent.type(screen.getByLabelText(m.resubmit_note()), 'Mahnung');
		await rerender({ ...given, open: false });
		await left('dialog');
		await rerender({ ...given, open: true });
		expect((await screen.findByRole('button', { name: m.resubmit_week() })).ariaPressed).toBe(
			'true'
		);
		expect(screen.getByLabelText(m.resubmit_note())).toHaveProperty('value', '');
		await userEvent.type(screen.getByLabelText(m.resubmit_note()), ' Kündigen ');
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		const day = presetDay('week', serverDay.today());
		await waitFor(() => expect(action).toHaveBeenCalledExactlyOnceWith(day, 'Kündigen'));
	});

	it('takes no note longer than the API does, and counts its characters', async () => {
		open();
		const note = screen.getByLabelText<HTMLTextAreaElement>(m.resubmit_note());
		await userEvent.click(note);
		await userEvent.paste('x'.repeat(MAX_NOTE + 1));
		expect(note.value).toHaveLength(MAX_NOTE);
		const most = formatNumber(MAX_NOTE);
		expect(screen.getByText(`${most} / ${most}`)).toBeTruthy();
	});

	it('takes a day of one’s own, never one before today', async () => {
		const action = open();
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_date() }));
		const input = screen.getByLabelText(m.resubmit_day());
		const yesterday = isoDayUtc(utcDay(serverDay.today()).getTime() - DAY_MS);
		await fireEvent.input(input, { target: { value: yesterday } });
		const submit = screen.getByRole('button', { name: m.document_resubmit() });
		expect(input.getAttribute('aria-invalid')).toBe('true');
		expect((submit as HTMLButtonElement).disabled).toBe(true);
		expect(input.getAttribute('min')).toBe(serverDay.today());
		expect(input.getAttribute('aria-describedby')).toBeTruthy();
		expect(said(input)).toBe(m.reason_resubmission_in_past({ day: weekdayDate(yesterday) }));
		await fireEvent.input(input, { target: { value: '2999-12-31' } });
		expect((submit as HTMLButtonElement).disabled).toBe(false);
		await userEvent.click(submit);
		await waitFor(() => expect(action).toHaveBeenCalledWith('2999-12-31', ''));
	});

	it('calls no day cleared one before today, and holds the button', async () => {
		open();
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_date() }));
		const input = screen.getByLabelText(m.resubmit_day());
		await fireEvent.input(input, { target: { value: '' } });
		expect(input.getAttribute('aria-invalid')).toBe('true');
		expect(screen.getByRole('button', { name: m.document_resubmit() })).toHaveProperty(
			'disabled',
			true
		);
		expect(said(input)).toBe('');
	});

	it('counts from the server’s day, not from the browser’s', async () => {
		// 11:00 UTC on 15 December: the 16th on Kiritimati, still the 15th on the server (Berlin).
		fixedDate('2026-12-15T11:00:00Z', FAR_EAST);
		const action = open();
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_date() }));
		const input = screen.getByLabelText(m.resubmit_day());
		expect(input.getAttribute('min')).toBe('2026-12-15');
		await fireEvent.input(input, { target: { value: '2026-12-15' } });
		expect(input.getAttribute('aria-invalid')).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_tomorrow() }));
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(action).toHaveBeenCalledWith('2026-12-16', ''));
	});

	it('keeps the day chosen and asks for the run once while its caller reads anew', async () => {
		const sent: Sent[] = [];
		vi.stubGlobal('fetch', fakeApi(recording(ruleDates(), sent)));
		const given = {
			open: true,
			title: m.document_resubmit(),
			submitLabel: m.document_resubmit(),
			note: 'Zahlung prüfen',
			rules: [{ id: 'r', name: 'Wiedervorlage' }],
			action: vi.fn(async () => {})
		};
		const { rerender } = render(ResubmitDialog, given);
		await userEvent.click(screen.getByRole('button', { name: m.resubmit_date() }));
		await fireEvent.input(screen.getByLabelText(m.resubmit_day()), {
			target: { value: '2999-12-31' }
		});
		// The same state, new objects.
		await rerender({ ...given, rules: [{ id: 'r', name: 'Wiedervorlage' }] });
		expect(screen.getByLabelText(m.resubmit_day())).toHaveProperty('value', '2999-12-31');
		await settled();
		expect(sent.filter((call) => call.path === '/api/v1/rules/dates')).toHaveLength(1);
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
