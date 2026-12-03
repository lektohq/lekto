/**
 * Which decisions the numbers of the page "System" count (`via` of `/automation`): all, those
 * made in Lekto itself (a session), or those over an API token (an agent through MCP, a script),
 * to tell the automation against a person from it against an agent (Tobi, 02.12.2026).
 */
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';

export type DecidedVia = components['schemas']['DecidedVia'] | 'all';

export const DECIDED_VIA: { value: DecidedVia; label: () => string }[] = [
	{ value: 'all', label: m.decided_by_all },
	{ value: 'session', label: m.decided_by_session },
	{ value: 'token', label: m.decided_by_token }
];

/** The query parameter for `via`: left out for all. */
export function viaQuery(via: DecidedVia): components['schemas']['DecidedVia'] | undefined {
	return via === 'all' ? undefined : via;
}
