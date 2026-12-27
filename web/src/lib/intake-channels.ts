/**
 * What the intake channels share (System › Eingangskanäle): a mailbox and an intake folder are
 * looked into every few minutes, show the state of their runs in one badge, and take what no
 * rule takes by one fallback: nothing, or everything for one person.
 */
import { formatDate, formatMoment, formatNumber } from '#lib/i18n.ts';
import { userChoices, type UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText, type Reason } from '#lib/reasons.ts';
import type { Tone } from '#lib/tones.ts';

/** The intervals offered, in minutes. */
export const INTERVALS = [1, 5, 15, 30, 60, 180, 720, 1440] as const;

/** The fallback "nothing" in the one choice of the fallback and its person. */
export const NOTHING = 'nothing';

/** "every 5 minutes", "every hour", "once a day". */
export function intervalLabel(minutes: number): string {
	if (minutes === 1) return m.mail_interval_minute();
	if (minutes < 60) return m.mail_interval_minutes({ count: formatNumber(minutes) });
	if (minutes === 60) return m.mail_interval_hour();
	if (minutes === 1440) return m.mail_interval_day();
	if (minutes % 60 === 0) return m.mail_interval_hours({ count: formatNumber(minutes / 60) });
	return m.mail_interval_minutes({ count: formatNumber(minutes) });
}

/** The intervals to choose from, with the channel's own where it is none of them. */
export function intervalOptions(current: number): { value: string; label: string }[] {
	const minutes: number[] = [...INTERVALS];
	if (!minutes.includes(current)) minutes.push(current);
	return minutes
		.sort((a, b) => a - b)
		.map((value) => ({ value: String(value), label: intervalLabel(value) }));
}

/** The tones of a channel's runs. */
type RunTone = 'green' | 'red' | 'muted';
/** The tones of a channel's badge: `yellow` waits for someone before the first run. */
export type StatusTone = RunTone | 'yellow';

/** The state of a channel's runs: failing, working, or not run yet. */
export function toneOf(status: {
	error?: Reason | null;
	last_success_at?: string | null;
}): RunTone {
	if (status.error) return 'red';
	return status.last_success_at ? 'green' : 'muted';
}

/** The state of a channel's runs as its badge shows it, in the channel's words. */
export function statusOf(
	status: { error?: Reason | null; last_success_at?: string | null },
	labels: Record<RunTone, () => string>
): { tone: StatusTone; label: string } {
	const tone = toneOf(status);
	return { tone, label: labels[tone]() };
}

/** When the channel last worked, else when it last tried; null when it never ran. */
export function lastRun(status: {
	last_attempt_at?: string | null;
	last_success_at?: string | null;
}): string | null {
	if (status.last_success_at)
		return m.mail_last_success({ when: formatMoment(status.last_success_at) });
	if (status.last_attempt_at)
		return m.mail_last_attempt({ when: formatMoment(status.last_attempt_at) });
	return null;
}

/** Why Lekto set the fallback to nothing, as the first caution of a channel's row (none: none). */
export function fallbackCaution(
	reason: Reason | null | undefined
): { key: string; text: string }[] {
	return reason ? [{ key: 'fallback', text: reasonText(reason) }] : [];
}

/** What the head of a channel's page shows of it, in the words of its kind (`mailboxes.ts`,
 * `intake-folders.ts`). */
export function headOf<C extends { enabled: boolean; status: { error?: Reason | null } }>(
	channel: C,
	words: {
		statusOf: (channel: C) => { tone: StatusTone; label: string };
		summaryOf: (channel: C) => string;
		cautions: (channel: C) => { key: string; text: string }[];
		/** Whether it runs; without it, whenever it is not paused. */
		ready?: (channel: C) => boolean;
	}
) {
	return {
		enabled: channel.enabled,
		ready: words.ready ? words.ready(channel) : channel.enabled,
		status: words.statusOf(channel),
		summary: words.summaryOf(channel),
		error: channel.status.error,
		cautions: words.cautions(channel)
	};
}

/** What a channel takes without a rule. */
export interface Fallback {
	fallback: 'nothing' | 'everything';
	fallback_user_id: string | null;
}

/** The one choice of the form: `NOTHING`, or the person everything is taken for. */
export function fallbackChoice(channel: Fallback | null): string {
	return channel?.fallback === 'everything' ? (channel.fallback_user_id ?? NOTHING) : NOTHING;
}

/** The choice of the form as the API takes it. */
export function fallbackBody(choice: string): Fallback {
	const everything = choice !== NOTHING;
	return {
		fallback: everything ? 'everything' : 'nothing',
		fallback_user_id: everything ? choice : null
	};
}

/** "Nothing", then "everything for <person>" for each active person (and the chosen one). */
export function fallbackOptions(
	users: readonly UserName[],
	chosen: string
): { value: string; label: string }[] {
	return [
		{ value: NOTHING, label: m.mail_fallback_nothing() },
		...userChoices(users, [chosen]).map(({ value, label }) => ({
			value,
			label: m.mail_fallback_everything({ name: label })
		}))
	];
}

/** How many items of a log's counts by outcome have one of `outcomes` (all: every one). */
export function outcomeCount<O extends string>(
	counts: Partial<Record<O, number>>,
	outcomes: readonly O[] | undefined
): number {
	return (Object.entries(counts) as [O, number | undefined][]).reduce(
		(sum, [outcome, count]) => (!outcomes || outcomes.includes(outcome) ? sum + (count ?? 0) : sum),
		0
	);
}

/** The views of a channel's log page, with the words of their tabs and badges. */
export const VIEW_LABELS = {
	all: m.mailbox_view_all,
	taken: m.mailbox_view_taken,
	no_rule: m.mailbox_view_no_rule,
	too_large: m.mailbox_view_too_large,
	failed: m.mailbox_view_failed,
	known: m.mailbox_view_known
} satisfies Record<string, () => string>;

/** Lane colours mean state (web/DESIGN.md "Badges"): taken green, left out yellow, failed red. */
export const VIEW_TONE = {
	taken: 'green',
	no_rule: 'muted',
	too_large: 'yellow',
	failed: 'red',
	known: 'muted'
} satisfies Record<string, Tone>;

/** The entries of `table` under `keys`: the views a channel has. */
export function pick<T, K extends keyof T>(table: T, keys: readonly K[]): Pick<T, K> {
	return Object.fromEntries(keys.map((key) => [key, table[key]])) as Pick<T, K>;
}

/** Who took an item, under the badge: a rule or the fallback (`fallback`), what else the channel
 * says (`extra`), afterwards: when. */
export function takenLine(
	item: { rule?: string | null; later: boolean; decided_at?: string | null },
	fallback: string,
	extra?: string
): string {
	const parts = [item.rule ? m.mailbox_by_rule({ name: item.rule }) : fallback];
	if (extra) parts.push(extra);
	if (item.later && item.decided_at) {
		parts.push(m.mailbox_later({ date: formatDate(item.decided_at, { dateStyle: 'short' }) }));
	}
	return parts.join(' · ');
}

/** A line under the badge that wants attention: the rule that takes a waiting item at the next
 * run, an item gone from its source, why it came out as it did. `reasonFor` names the outcomes
 * whose reason is shown (none given: every one). */
export function noteOf(
	item: {
		outcome: string;
		next_rule?: { name: string } | null;
		gone_at?: string | null;
		reason?: Reason | null;
	},
	texts: { next: (name: string) => string; gone: () => string },
	reasonFor?: ReadonlySet<string>
): string {
	if (item.next_rule) return texts.next(item.next_rule.name);
	if (item.outcome === 'no_rule' && item.gone_at) return texts.gone();
	if (item.reason && (!reasonFor || reasonFor.has(item.outcome))) return reasonText(item.reason);
	return '';
}

/** The note over a log: how many waiting items which rules take at the next run. */
export function waitingNote(
	waiting: { rule: { name: string }; count: number }[],
	texts: { one: (rules: string) => string; many: (count: number, rules: string) => string }
): string {
	const count = waiting.reduce((sum, item) => sum + item.count, 0);
	if (count === 0) return '';
	const rules = waiting
		.map((item) =>
			m.mailbox_waiting_rule({ name: item.rule.name, count: formatNumber(item.count) })
		)
		.join(', ');
	return count === 1 ? texts.one(rules) : texts.many(count, rules);
}
