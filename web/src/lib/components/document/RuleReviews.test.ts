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
const review = (ruleId: string, rule: string, text: string) => ({
	reason: { code: 'text' as const, params: { text }, rule },
	rule_id: ruleId,
	version: 1,
	since
});
const reviews = [
	review('resubmit', 'Wiedervorlage', 'Zahlung prüfen'),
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
					'GET /api/v1/documents/doc-1/resubmission': () => ({
						resubmission: due,
						rules: [{ id: 'resubmit', name: 'Wiedervorlage' }]
					}),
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
			await screen.findByText(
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
		await vi.waitFor(() =>
			expect(screen.getByRole('button', { name: m.resubmission_later() })).toBeTruthy()
		);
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
		expect(sent.map((call) => call.path)).toContain('/api/v1/documents/doc-1/resubmission');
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

	it('asks for the rules on the resubmission once while the view reads the document anew', async () => {
		const given = {
			documentId: 'doc-1',
			reviews,
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn()
		};
		const { rerender } = render(RuleReviews, given);
		const meta = m.review_resubmission_meta({
			day: formatDate(due.set_at),
			rule: 'Wiedervorlage',
			version: '1',
			since: formatMoment(since)
		});
		expect(await screen.findByText(meta)).toBeTruthy();
		// The same state, new objects.
		await rerender({
			...given,
			reviews: reviews.map((one) => ({ ...one })),
			resubmission: { ...due }
		});
		expect(screen.getByText(meta)).toBeTruthy();
		await settled();
		expect(
			sent.filter((call) => call.path === '/api/v1/documents/doc-1/resubmission')
		).toHaveLength(1);
	});

	it('drops the late answer for a document left since', async () => {
		let release = () => {};
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents/doc-1/resubmission': () =>
					new Promise((resolve) => {
						release = () =>
							resolve({ resubmission: due, rules: [{ id: 'resubmit', name: 'Wiedervorlage' }] });
					}),
				'GET /api/v1/documents/doc-2/resubmission': () => ({ resubmission: due, rules: [] })
			})
		);
		const given = {
			documentId: 'doc-1',
			reviews,
			confirmable: true,
			resubmission: due,
			editable: true,
			onconfirm: vi.fn()
		};
		const { rerender } = render(RuleReviews, given);
		await rerender({ ...given, documentId: 'doc-2' });
		await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalledTimes(2));
		release();
		await settled();
		expect(
			screen.getByText(
				m.review_rule_meta({ rule: 'Wiedervorlage', version: '1', since: formatMoment(since) })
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
		expect(await screen.findByText(m.review_rules_held())).toBeTruthy();
		expect(screen.getByRole('button', { name: m.resubmission_later() })).toHaveProperty(
			'disabled',
			true
		);
	});
});
