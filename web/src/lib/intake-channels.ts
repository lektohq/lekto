/**
 * What the intake channels share (System › Eingangskanäle): a mailbox and an intake folder are
 * looked into every few minutes, show the state of their runs in one badge, and take what no
 * rule takes by one fallback: nothing, or everything for one person.
 */
import { formatNumber } from '#lib/i18n.ts';
import { userChoice, type UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Reason } from '#lib/reasons.ts';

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

export type StatusTone = 'green' | 'red' | 'muted';

/** The state of a channel's runs: failing, working, or not run yet. */
export function toneOf(status: {
	error?: Reason | null;
	last_success_at?: string | null;
}): StatusTone {
	if (status.error) return 'red';
	return status.last_success_at ? 'green' : 'muted';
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

/** "Nothing", then "everything for <person>" for each active person (and the chosen one); with
 * `only`, that person alone (and the chosen one): who is no admin takes for themselves. */
export function fallbackOptions(
	users: readonly UserName[],
	chosen: string,
	only?: string
): { value: string; label: string }[] {
	return [
		{ value: NOTHING, label: m.mail_fallback_nothing() },
		...users
			.filter((user) => user.active || user.id === chosen)
			.filter((user) => only === undefined || user.id === only || user.id === chosen)
			.map((user) => ({
				value: user.id,
				label: m.mail_fallback_everything({ name: userChoice(user) })
			}))
	];
}

/** Whether a fallback or a rule takes for another person than `viewer` (`chosen` a user's id,
 * `NOTHING` or none): then only an admin changes whom it takes for (`take_for_others`). */
export function takesForOther(chosen: string, viewer: string | undefined): boolean {
	return chosen !== NOTHING && chosen !== '' && chosen !== viewer;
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
