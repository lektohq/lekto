/**
 * What the pages of a folder rule load besides the rule: the intake folders, the users and
 * every space; the names a rule shows are those of a mail rule (`namesOf`).
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { Names } from '#lib/folder-rules.ts';
import type { IntakeFolder } from '#lib/intake-folders.ts';
import { namesOf as mailNames } from '#lib/mail-rule-lookup.ts';
import type { Space, UserName } from '#lib/masterdata.svelte.ts';

export interface FolderRuleLookup {
	folders: IntakeFolder[];
	users: UserName[];
	spaces: Space[];
}

export async function loadFolderRuleLookup(): Promise<FolderRuleLookup> {
	const [folders, users, spaces] = await Promise.all([
		unwrap(api.GET('/api/v1/intake-folders')),
		unwrap(api.GET('/api/v1/users')),
		unwrap(api.GET('/api/v1/spaces', { params: { query: { all_users: true } } }))
	]);
	return { folders, users, spaces };
}

/** The names a folder rule shows: a person as a choice names them, spaces by name. */
export function namesOf(lookup: Pick<FolderRuleLookup, 'users' | 'spaces'>): Names {
	return mailNames({ ...lookup, types: [] });
}
