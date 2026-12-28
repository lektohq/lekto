import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { fakeApi, ruleDates } from '#lib/testing/api.ts';
import { resubmissionOf, ruleReviewOf } from '#lib/testing/documents.ts';
import { FAR_EAST, fixedDate, settled } from '#lib/testing/time.ts';
import RuleReviews from './RuleReviews.svelte';

const since = '2026-01-15T05:00:00Z';
const other = ruleReviewOf({
	text: 'Betrag prüfen',
	rule: 'Prüfen',
	rule_id: 'check',
	version: 1,
	since
});
/** The review of a rule that counts from the resubmission, and that of another rule. */
const reviews = [
	ruleReviewOf({
		text: 'Zahlung prüfen',
		rule: 'Wiedervorlage',
		rule_id: 'resubmit',
		version: 1,
		since,
		by_resubmission: true
	}),
	other
];
const due = resubmissionOf({ day: serverDay.today() });
/** A green document's reviews, its resubmission due, as an editor sees them. */
const given = {
	reviews,
	confirmable: true,
	resubmission: due,
	editable: true,
	onconfirm: vi.fn(),
	onlater: vi.fn(async () => {})
};
let api: ReturnType<typeof fakeApi>;

beforeEach(() => {
	api = fakeApi(ruleDates());
	vi.stubGlobal('fetch', api);
});

describe('RuleReviews', () => {
	it('marks the review a rule on the resubmission asked, and puts it off to a later day', async () => {
		const onlater = vi.fn(async () => {});
		render(RuleReviews, { ...given, onlater });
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
		const day = presetDay('week', serverDay.today());
		await waitFor(() => expect(onlater).toHaveBeenCalledExactlyOnceWith(day, 'Zahlung prüfen'));
	});

	it('offers no "Später" without a due resubmission, nor to a reader', () => {
		render(RuleReviews, { ...given, resubmission: { ...due, day: '2999-12-31' } });
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		expect(screen.getByText(m.review_rules_hint())).toBeTruthy();
		// Without the clock until it is due.
		expect(
			screen.getByText(
				m.review_rule_meta({ rule: 'Wiedervorlage', version: '1', since: formatMoment(since) })
			)
		).toBeTruthy();
		render(RuleReviews, { ...given, confirmable: false, editable: false });
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
	});

	it('offers "Später" by the server’s day, not by the browser’s', async () => {
		// 11:00 UTC on 15 December: the 16th on Kiritimati, still the 15th on the server (Berlin).
		fixedDate('2026-12-15T11:00:00Z', FAR_EAST);
		render(RuleReviews, { ...given, resubmission: { ...due, day: '2026-12-16' } });
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		render(RuleReviews, { ...given, resubmission: { ...due, day: '2026-12-15' } });
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toBeTruthy();
	});

	it('offers "Später" only beside a review a rule on the resubmission asked', async () => {
		const others = [other];
		render(RuleReviews, { ...given, reviews: others });
		await settled();
		expect(screen.queryByRole('button', { name: m.resubmission_later() })).toBeNull();
		expect(screen.getByRole('button', { name: m.review_confirm() })).toBeTruthy();
		expect(screen.getByText(m.review_rules_hint_due_confirm())).toBeTruthy();
		const { container } = render(RuleReviews, {
			...given,
			reviews: others,
			confirmable: false,
			held: true
		});
		await settled();
		expect(within(container).queryAllByRole('button')).toHaveLength(0);
		expect(within(container).queryByText(m.review_rules_held())).toBeNull();
	});

	it('says its hint and offers its buttons at once, as they stay', async () => {
		render(RuleReviews, given);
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
		expect(api).not.toHaveBeenCalled();
	});

	it('offers "Später" beside the review of a rule on the resubmission switched off since', async () => {
		// The rules the resubmission sets off leave a rule switched off out; "later" ends its
		// review all the same.
		render(RuleReviews, { ...given, reviews: [{ ...reviews[0], rule_id: 'switched-off' }] });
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
		render(RuleReviews, { ...given, confirmable: false, held: true });
		expect(screen.getByText(m.review_rules_held())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toHaveProperty(
			'disabled',
			true
		);
	});
});
