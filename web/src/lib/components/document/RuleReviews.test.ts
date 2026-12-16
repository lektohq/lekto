import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { fakeApi, noContent, recording, type Sent } from '#lib/testing/api.ts';
import { fakeTime, settled } from '#lib/testing/time.ts';
import RuleReviews from './RuleReviews.svelte';

const since = '2026-01-15T05:00:00Z';
/** A review a rule asked; `byResubmission`: its rule counts from the resubmission. */
const review = (ruleId: string, rule: string, text: string, byResubmission = false) => ({
	reason: { code: 'text' as const, params: { text }, rule },
	rule_id: ruleId,
	version: 1,
	since,
	by_resubmission: byResubmission
});
const reviews = [
	review('resubmit', 'Wiedervorlage', 'Zahlung prüfen', true),
	review('check', 'Prüfen', 'Betrag prüfen')
];
const due = {
	day: serverDay.today(),
	note: 'Zahlung prüfen',
	set_at: '2026-01-08T09:00:00Z',
	set_by: 'erika',
	rule_id: null
};
let sent: Sent[] = [];

beforeEach(() => {
	sent = [];
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
					'POST /api/v1/documents/doc-1/resubmission/later': () => noContent()
				},
				sent
			)
		)
	);
});

describe('RuleReviews', () => {
	it('marks the review a rule on the resubmission asked, and puts it off to a later day', async () => {
		const onlater = vi.fn();
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews,
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn(),
			onlater
		});
		expect(
			screen.getByText(
				m.review_resubmission_meta({
					day: formatDate(due.set_at),
					rule: 'Wiedervorlage',
					version: '1',
					since: formatMoment(since)
				})
			)
		).toBeTruthy();
		expect(
			screen.getByText(
				m.review_rule_meta({ rule: 'Prüfen', version: '1', since: formatMoment(since) })
			)
		).toBeTruthy();
		expect(screen.getByText(m.review_rules_hint_due())).toBeTruthy();
		await userEvent.click(screen.getByRole('button', { name: m.resubmission_later() }));
		expect(screen.getByRole('textbox', { name: m.resubmit_note() })).toHaveProperty(
			'value',
			'Zahlung prüfen'
		);
		await userEvent.click(screen.getByRole('button', { name: m.document_resubmit() }));
		await vi.waitFor(() => expect(onlater).toHaveBeenCalled());
		expect(sent.find((call) => call.method === 'POST')?.body).toEqual({
			day: presetDay('week', serverDay.today()),
			note: 'Zahlung prüfen'
		});
	});

	it('offers no "Später" without a due resubmission, nor to a reader', () => {
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews,
			confirmable: true,
			resubmission: { ...due, day: '2999-12-31' },
			editable: true,
			onconfirm: vi.fn()
		});
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		expect(screen.getByText(m.review_rules_hint())).toBeTruthy();
		// Without the clock until it is due.
		expect(
			screen.getByText(
				m.review_rule_meta({ rule: 'Wiedervorlage', version: '1', since: formatMoment(since) })
			)
		).toBeTruthy();
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews,
			confirmable: false,
			resubmission: due,
			editable: false,
			onconfirm: vi.fn()
		});
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
	});

	it('offers "Später" by the server’s day, not by the browser’s', async () => {
		// 11:00 UTC on 15 December: the 16th on Kiritimati, still the 15th on the server (Berlin).
		vi.stubEnv('TZ', 'Pacific/Kiritimati');
		fakeTime();
		vi.setSystemTime(new Date('2026-12-15T11:00:00Z'));
		const props = { documentId: 'doc-1', reviews, confirmable: true, editable: true };
		const tomorrow = { ...due, day: '2026-12-16' };
		render(RuleReviews, { ...props, resubmission: tomorrow, onconfirm: vi.fn() });
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		render(RuleReviews, {
			...props,
			resubmission: { ...due, day: '2026-12-15' },
			onconfirm: vi.fn()
		});
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toBeTruthy();
	});

	it('offers "Später" only beside a review a rule on the resubmission asked', async () => {
		const others = [review('check', 'Prüfen', 'Betrag prüfen')];
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews: others,
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn()
		});
		await settled();
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		expect(screen.getByRole('button', { name: m.review_confirm() })).toBeTruthy();
		expect(screen.getByText(m.review_rules_hint_due_confirm())).toBeTruthy();
		const { container } = render(RuleReviews, {
			documentId: 'doc-1',
			reviews: others,
			confirmable: false,
			resubmission: due,
			editable: true,
			held: true,
			onconfirm: vi.fn()
		});
		await settled();
		expect(within(container).queryAllByRole('button')).toHaveLength(0);
		expect(within(container).queryByText(m.review_rules_held())).toBeNull();
	});

	it('says its hint and offers its buttons at once, as they stay', async () => {
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews,
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn()
		});
		const region = screen.getByRole('status');
		const shown = () => ({
			hint: region.querySelector('p')?.textContent?.trim(),
			buttons: [...region.querySelectorAll('button')].map((button) => button.textContent?.trim())
		});
		const first = shown();
		expect(first).toEqual({
			hint: m.review_rules_hint_due(),
			buttons: [m.review_confirm(), m.resubmission_later()]
		});
		await settled();
		expect(shown()).toEqual(first);
		expect(sent).toEqual([]);
	});

	it('offers "Später" beside the review of a rule on the resubmission switched off since', async () => {
		// The rules the resubmission sets off leave a rule switched off out; "later" ends its
		// review all the same.
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/doc-1/resubmission': () => ({ resubmission: due, rules: [] })
			})
		);
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews: [review('switched-off', 'Wiedervorlage', 'Zahlung prüfen', true)],
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn()
		});
		await settled();
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toBeTruthy();
		expect(screen.getByText(m.review_rules_hint_due())).toBeTruthy();
		expect(
			screen.getByText(
				m.review_resubmission_meta({
					day: formatDate(due.set_at),
					rule: 'Wiedervorlage',
					version: '1',
					since: formatMoment(since)
				})
			)
		).toBeTruthy();
	});

	it('holds "Später" while the form holds changes', async () => {
		render(RuleReviews, {
			documentId: 'doc-1',
			reviews,
			confirmable: false,
			resubmission: due,
			editable: true,
			held: true,
			onconfirm: vi.fn()
		});
		expect(screen.getByText(m.review_rules_held())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toHaveProperty(
			'disabled',
			true
		);
	});
});
