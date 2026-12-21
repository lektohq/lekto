/**
 * The log of an intake folder: what became of each file Lekto looked at, in the words of its
 * page, as the log of a mailbox (`#lib/mail-log.ts`).
 */
import type { components } from '#lib/api/schema.ts';
import { formatNumber, quoted } from '#lib/i18n.ts';
import {
	noteOf as channelNoteOf,
	outcomeCount,
	pick,
	takenLine,
	VIEW_LABELS as ALL_VIEW_LABELS,
	VIEW_TONE as ALL_VIEW_TONE,
	waitingNote
} from '#lib/intake-channels.ts';
import { m } from '#lib/paraglide/messages.js';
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

export const VIEW_LABELS: Record<FolderView, () => string> = pick(ALL_VIEW_LABELS, VIEWS);

/** Lane colours mean state (web/DESIGN.md "Badges"): taken green, failed red. */
export const VIEW_TONE: Record<FolderOutcome, Tone> = pick(ALL_VIEW_TONE, [
	'taken',
	'no_rule',
	'known',
	'failed'
]);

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
	return takenLine(item, m.folder_by_fallback());
}

/** A line under the badge that wants attention: the rule that takes a waiting file at the next
 * run, a file gone from the folder, why it failed or could not leave. */
export function noteOf(item: FolderFile): string {
	return channelNoteOf(item, { next: (name) => m.folder_next_rule({ name }), gone: m.folder_gone });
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
	return waitingNote(
		summary.waiting.map((item) => ({ rule: item.rule, count: item.files })),
		{
			one: (rules) => m.folder_waiting_note_one({ rules }),
			many: (count, rules) => m.folder_waiting_note({ count: formatNumber(count), rules })
		}
	);
}
