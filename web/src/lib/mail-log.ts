/**
 * The log of a mailbox: what became
 * of each mail it fetched, in the words of its page. The outcomes of the API come together as the
 * page's views: "Übernommen" holds a mail a rule took with nothing in it to take as well.
 */
import type { components } from '#lib/api/schema.ts';
import { formatNumber } from '#lib/i18n.ts';
import {
	noteOf as channelNoteOf,
	outcomeCount,
	pick,
	takenLine,
	VIEW_LABELS as ALL_VIEW_LABELS,
	VIEW_TONE as ALL_VIEW_TONE,
	waitingNote
} from '#lib/intake-channels.ts';
import { stepText } from '#lib/mail-rules.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText } from '#lib/reasons.ts';
import type { Tone } from '#lib/tones.ts';

export type MailItem = components['schemas']['MailOut'];
export type MailOutcome = components['schemas']['MailOutcome'];
export type MailSummary = components['schemas']['MailSummaryOut'];

export const VIEWS = ['all', 'taken', 'no_rule', 'too_large', 'failed', 'known'] as const;
export type MailView = (typeof VIEWS)[number];

export const VIEW_OUTCOMES: Record<MailView, MailOutcome[] | undefined> = {
	all: undefined,
	taken: ['taken', 'nothing'],
	no_rule: ['no_rule'],
	too_large: ['too_large'],
	failed: ['failed'],
	known: ['known']
};

export const VIEW_LABELS: Record<MailView, () => string> = pick(ALL_VIEW_LABELS, VIEWS);

/** The view a mail's outcome belongs to, for its badge. */
export function viewOf(outcome: MailOutcome): MailView {
	return outcome === 'nothing' ? 'taken' : outcome;
}

export const VIEW_TONE: Record<Exclude<MailView, 'all'>, Tone> = pick(ALL_VIEW_TONE, [
	'taken',
	'no_rule',
	'too_large',
	'failed',
	'known'
]);

/** How many mails of the summary a view shows. */
export const viewCount = (summary: MailSummary, view: MailView): number =>
	outcomeCount(summary.counts, VIEW_OUTCOMES[view]);

/** Who took it, under the badge: a rule (afterwards: when), the fallback, nothing in it. */
export function takenText(item: MailItem): string {
	if (item.outcome !== 'taken' && item.outcome !== 'nothing') return '';
	return takenLine(
		item,
		m.mailbox_by_fallback(),
		item.outcome === 'nothing' ? m.mailbox_nothing_taken() : undefined
	);
}

// The outcomes whose reason stands under the badge.
const NOTED = new Set<MailItem['outcome']>(['too_large', 'failed', 'taken', 'nothing']);

/** A line under the badge that wants attention: the rule that takes a waiting mail at the next
 * fetch, a mail gone from its folder, why it was left out or failed, the attachments a taken
 * one left beyond the limit. */
export function noteOf(item: MailItem): string {
	return channelNoteOf(
		item,
		{ next: (name) => m.mailbox_next_rule({ name }), gone: m.mailbox_gone },
		NOTED
	);
}

/** What happened on the server, the steps done; a refused one apart (`failedSteps`). */
export function stepsDone(item: MailItem): string {
	return item.steps
		.filter((step) => !step.failed)
		.map((step) => stepText(step))
		.join(', ');
}

export function failedSteps(item: MailItem): string[] {
	return item.steps.flatMap((step) =>
		step.failed
			? [m.mailbox_step_failed({ step: stepText(step), reason: reasonText(step.failed) })]
			: []
	);
}

/** The note over the log: how many waiting mails which rules take at the next fetch. */
export function waitingText(summary: MailSummary): string {
	return waitingNote(
		summary.waiting.map((item) => ({ rule: item.rule, count: item.mails })),
		{
			one: (rules) => m.mailbox_waiting_note_one({ rules }),
			many: (count, rules) => m.mailbox_waiting_note({ count: formatNumber(count), rules })
		}
	);
}
