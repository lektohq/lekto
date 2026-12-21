/**
 * Saving a rule switched off: a new rule is created switched off, a changed one saved switched
 * off, each in one request (`enabled: false`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-rules.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import type { WrittenDefinition } from '#lib/rules/model.ts';

type Rule = components['schemas']['RuleOut'];

/** Where a new rule belongs: `global`, or the id of its space. */
export const GLOBAL = 'global';

export async function createSwitchedOff(
	place: string,
	definition: WrittenDefinition
): Promise<Rule> {
	const body =
		place === GLOBAL
			? { scope: 'global' as const, ...definition }
			: { scope: 'space' as const, space_id: place, ...definition };
	return unwrap(api.POST('/api/v1/rules', { body: { ...body, enabled: false } }));
}

/** `place`: where the rule moves (`GLOBAL` or a space id); none: it stays where it is. */
export async function changeSwitchedOff(
	rule: Rule,
	definition: WrittenDefinition,
	place?: string
): Promise<Rule> {
	const body =
		place === undefined
			? definition
			: place === GLOBAL
				? { ...definition, scope: 'global' as const }
				: { ...definition, scope: 'space' as const, space_id: place };
	return unwrap(
		api.PUT('/api/v1/rules/{id}', {
			params: { path: { id: rule.id } },
			body: { ...body, enabled: false }
		})
	);
}

/** A rule of an intake channel saved switched off, in one request: a new one (`id` null)
 * created, a stored one changed (`#lib/rule-channel.ts`). */
export function saveSwitchedOff<F, R>(
	channel: {
		create: (form: F, enabled: boolean) => Promise<R>;
		change: (id: string, form: F, enabled: boolean) => Promise<R>;
	},
	id: string | null,
	form: F
): Promise<R> {
	return id ? channel.change(id, form, false) : channel.create(form, false);
}
