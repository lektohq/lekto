import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import {
	failedSteps,
	noteOf,
	stepsDone,
	takenText,
	viewCount,
	viewOf,
	VIEW_TONE,
	waitingText,
	type MailItem,
	type MailSummary
} from './mail-log.ts';

const ITEM: MailItem = {
	id: 'r1',
	folder: 'INBOX',
	subject: 'Ihre Rechnung',
	sender: 'Stadtwerke <rechnung@stadtwerke.example>',
	sent_at: null,
	arrived_at: '2026-11-04T09:00:00Z',
	fetched_at: '2026-11-04T09:01:00Z',
	size: 1200,
	outcome: 'taken',
	reason: null,
	rule: 'Strom',
	rule_id: 'u1',
	decided_at: '2026-11-04T09:01:00Z',
	later: false,
	documents: [{ id: 'd1', title: 'Rechnung' }],
	documents_hidden: 0,
	steps: [
		{ action: 'read', value: null, failed: null },
		{
			action: 'add_keyword',
			value: 'Lekto',
			failed: { code: 'mail_server_error', params: { detail: 'no keywords' } }
		}
	],
	gone_at: null,
	forgotten: false,
	waiting: false,
	next_rule: null
};

describe('the log of a mailbox', () => {
	it('says what a mail taken for nothing was, afterwards too', () => {
		const later = takenText({ ...ITEM, outcome: 'nothing', later: true });
		expect(later).toBe(
			[
				m.mailbox_by_rule({ name: 'Strom' }),
				m.mailbox_nothing_taken(),
				m.mailbox_later({ date: '11/4/26' })
			].join(' · ')
		);
	});

	it('notes the reason of a mail only where it was taken, left out or failed', () => {
		const reason = { code: 'mail_attachments_left', params: { count: 3, max: 100 } } as const;
		const said = m.reason_mail_attachments_left({ count: '3', max: '100' });
		for (const outcome of ['taken', 'nothing', 'too_large', 'failed'] as const) {
			expect(noteOf({ ...ITEM, outcome, reason }), outcome).toBe(said);
		}
		expect(noteOf({ ...ITEM, outcome: 'no_rule', reason })).toBe('');
	});

	it('puts the steps done apart from a refused one', () => {
		expect(stepsDone(ITEM)).toBe(m.mail_rule_after_read());
		expect(failedSteps(ITEM)).toEqual([
			m.mailbox_step_failed({
				step: m.mail_rule_after_add_keyword({ keyword: 'Lekto' }),
				reason: m.reason_mail_server_error({ detail: 'no keywords' })
			})
		]);
	});

	it('shows a mail left out as too large in yellow, one that failed in red', () => {
		expect([VIEW_TONE.too_large, VIEW_TONE.failed]).toEqual(['yellow', 'red']);
	});

	it('counts the views and names the waiting mails by rule', () => {
		const summary: MailSummary = {
			counts: { taken: 3, nothing: 1, no_rule: 5, failed: 1 },
			rules: [],
			waiting: [
				{ rule: { id: 'u1', name: 'Test', enabled: true }, mails: 12 },
				{ rule: { id: 'u2', name: 'Rechnungen', enabled: true }, mails: 2 }
			],
			kept: 500
		};
		expect(viewCount(summary, 'all')).toBe(10);
		expect(viewCount(summary, 'taken')).toBe(4);
		expect(viewCount(summary, 'known')).toBe(0);
		expect(viewOf('nothing')).toBe('taken');
		expect(waitingText(summary)).toBe(
			m.mailbox_waiting_note({
				count: 14,
				rules: `${m.mailbox_waiting_rule({ name: 'Test', count: 12 })}, ${m.mailbox_waiting_rule({ name: 'Rechnungen', count: 2 })}`
			})
		);
		const one = { ...summary, waiting: [{ ...summary.waiting[0], mails: 1 }] };
		expect(waitingText(one)).toBe(
			m.mailbox_waiting_note_one({ rules: m.mailbox_waiting_rule({ name: 'Test', count: 1 }) })
		);
	});
});
