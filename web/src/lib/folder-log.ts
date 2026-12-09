/**
 * The log of an intake folder: what became of each file Lekto looked at, in the words of its
 * page, as the log of a mailbox (`#lib/mail-log.ts`).
 */
import type { components } from '#lib/api/schema.ts';
import { formatDate, formatNumber, quoted } from '#lib/i18n.ts';
import { outcomeCount } from '#lib/intake-channels.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText } from '#lib/reasons.ts';
import type { Tone } from '#lib/tones.ts';

export type FolderFile = components['schemas']['FolderFileOut'];
export type FolderOutcome = components['schemas']['FolderOutcome'];
export type FolderSummary = components['schemas']['FolderFileSummaryOut'];

export const VIEWS = ['all', 'taken', 'no_rule', 'known', 'failed'] as const;
export type FolderView = (typeof VIEWS)[number];

export const VIEW_OUTCOMES: Record<FolderView, FolderOutcome[] | undefined> = {
	all: undefined,
	taken: ['taken'],
	no_rule: ['no_rule'],
	known: ['known'],
	failed: ['failed']
};

export const VIEW_LABELS: Record<FolderView, () => string> = {
	all: m.mailbox_view_all,
	taken: m.mailbox_view_taken,
	no_rule: m.mailbox_view_no_rule,
	known: m.mailbox_view_known,
	failed: m.mailbox_view_failed
};

/** Lane colours mean state (web/DESIGN.md "Badges"): taken green, failed red. */
export const VIEW_TONE: Record<FolderOutcome, Tone> = {
	taken: 'green',
	no_rule: 'muted',
	known: 'muted',
	failed: 'red'
};

/** How many files of the summary a view shows. */
export const viewCount = (summary: FolderSummary, view: FolderView): number =>
	outcomeCount(summary.counts, VIEW_OUTCOMES[view]);

/** Who took it, under the badge: a rule (afterwards: when) or the fallback; for a file Lekto
 * had, the document it is. */
export function takenText(item: FolderFile): string {
	if (item.outcome === 'known') {
		return item.document ? m.folder_known_as({ title: quoted(item.document.title) }) : '';
	}
	if (item.outcome !== 'taken') return '';
	const parts = [item.rule ? m.mailbox_by_rule({ name: item.rule }) : m.folder_by_fallback()];
	if (item.later && item.decided_at) {
		parts.push(m.mailbox_later({ date: formatDate(item.decided_at, { dateStyle: 'short' }) }));
	}
	return parts.join(' · ');
}

/** A line under the badge that wants attention: the rule that takes a waiting file at the next
 * run, a file gone from the folder, why it failed or could not leave. */
export function noteOf(item: FolderFile): string {
	if (item.next_rule) return m.folder_next_rule({ name: item.next_rule.name });
	if (item.outcome === 'no_rule' && item.gone_at) return m.folder_gone();
	return item.reason ? reasonText(item.reason) : '';
}

/** Where the file went: deleted, moved (its path then, relative to the folder or absolute),
 * still there (waiting, or it could not leave yet), gone. */
export function wentText(item: FolderFile): string {
	if (item.after === 'deleted') return m.folder_went_deleted();
	if (item.after === 'moved') {
		return m.folder_went_moved({ target: item.moved_to ?? '' });
	}
	if (item.gone_at) return m.folder_went_gone();
	return m.folder_went_there();
}

/** The note over the log: how many waiting files which rules take at the next run. */
export function waitingText(summary: FolderSummary): string {
	const count = summary.waiting.reduce((sum, item) => sum + item.files, 0);
	if (count === 0) return '';
	const rules = summary.waiting
		.map((item) =>
			m.mailbox_waiting_rule({ name: item.rule.name, count: formatNumber(item.files) })
		)
		.join(', ');
	return count === 1
		? m.folder_waiting_note_one({ rules })
		: m.folder_waiting_note({ count: formatNumber(count), rules });
}
