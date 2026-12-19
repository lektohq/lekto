// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
import { formatDate } from '#lib/i18n.ts';
import type { Right } from '#lib/session.svelte.ts';

/** The tabs of the page "System"; the first is shown without `?tab=` and for an unknown one.
 * The jobs first; the maintenance is a dialog of theirs. */
export const SYSTEM_TABS = [
	'jobs',
	'automation',
	'classifier',
	'search',
	'intake',
	'configuration'
] as const;
export type SystemTab = (typeof SYSTEM_TABS)[number];

/** Tabs only some see, and the right a role gives for them: the intake channels, the
 * configuration. */
const GUARDED: Partial<Record<SystemTab, Right>> = {
	intake: 'manage:intake',
	configuration: 'manage:system'
};

/** The tabs a person sees, by what they `may`. */
export function systemTabs(may: (right: Right) => boolean): readonly SystemTab[] {
	return SYSTEM_TABS.filter((tab) => {
		const right = GUARDED[tab];
		return right === undefined || may(right);
	});
}

export function systemTab(
	params: Pick<URLSearchParams, 'get'>,
	may: (right: Right) => boolean
): SystemTab {
	const tab = params.get('tab') ?? '';
	const tabs = systemTabs(may);
	return (tabs as readonly string[]).includes(tab) ? (tab as SystemTab) : tabs[0];
}

/**
 * The label of a month on the history (`start`: its first day as ISO date): the short month name,
 * with the year when the history spans more than one (`withYear`).
 */
export function monthLabel(start: string, withYear: boolean): string {
	return formatDate(start, withYear ? { month: 'short', year: '2-digit' } : { month: 'short' });
}
