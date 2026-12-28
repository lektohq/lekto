/**
 * What the pages of a mail rule load besides the rule: the mailboxes, the users, every space
 * and the document types; and the names a rule shows.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-rules.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { Names } from '#lib/mail-rules.ts';
import type { Mailbox } from '#lib/mailboxes.ts';
import {
	spaceLabel,
	userChoice,
	type DocumentType,
	type IntakeSpace,
	type UserName
} from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';

export interface MailRuleLookup {
	mailboxes: Mailbox[];
	users: UserName[];
	spaces: IntakeSpace[];
	types: DocumentType[];
}

export async function loadMailRuleLookup(): Promise<MailRuleLookup> {
	const [mailboxes, users, spaces, types] = await Promise.all([
		unwrap(api.GET('/api/v1/mailboxes')),
		unwrap(api.GET('/api/v1/users')),
		unwrap(api.GET('/api/v1/intake-spaces')),
		unwrap(api.GET('/api/v1/document-types'))
	]);
	return { mailboxes, users, spaces, types };
}

/** The names a mail rule shows: a person as a choice names them, a personal space by its user
 * (`spaceLabel`), other spaces and types by name. */
export function namesOf(lookup: Pick<MailRuleLookup, 'users' | 'spaces' | 'types'>): Names {
	return {
		user: (id) => {
			const user = lookup.users.find((entry) => entry.id === id);
			return user ? userChoice(user) : m.rule_unknown();
		},
		space: (id) => {
			const space = lookup.spaces.find((entry) => entry.id === id);
			return space ? spaceLabel(space, lookup.users, session.user?.id) : m.rule_unknown();
		},
		type: (id) => lookup.types.find((entry) => entry.id === id)?.name ?? m.rule_unknown()
	};
}
