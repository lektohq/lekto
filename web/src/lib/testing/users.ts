/** Builders of users for tests, in the form the API sends them: who one is, the account as an
 * admin manages it, the profile, an API token. The names of a list: `userOf` in
 * `master-data.ts`. */
import type { components } from '#lib/api/schema.ts';
import { AREAS, type Right } from '#lib/token-rights.ts';

type Schemas = components['schemas'];
type User = Schemas['UserOut'];
type Account = Schemas['AccountOut'];
type Profile = Schemas['ProfileOut'];
type Link = Schemas['LinkOut'];
type Token = Schemas['TokenOut'];

/** John Doe, an active user without a role or a personal space, as a change of a user answers. */
export function fullUserOf(changes: Partial<User> = {}): Required<User> {
	return {
		id: 'u1',
		username: 'john',
		display_name: null,
		personal_space_id: null,
		role: 'user',
		roles: [],
		roles_from_provider: false,
		active: true,
		deleted_at: null,
		created_at: '2026-10-01T08:00:00Z',
		...changes
	};
}

/** The account of that user, what an admin reads of them: a password, no second factor, nothing
 * from an identity provider. */
export function accountOf(changes: Partial<Account> = {}): Required<Account> {
	return {
		...fullUserOf(),
		has_password: true,
		totp_enabled: false,
		linked_accounts: [],
		admin_from_provider: false,
		...changes
	};
}

/** The link of a user to their account at the identity provider. */
export function linkOf(changes: Partial<Link> = {}): Required<Link> {
	return {
		issuer: 'https://idp.example',
		subject: '12345',
		created_at: '2026-10-02T08:00:00Z',
		...changes
	};
}

/** The profile of that user, nothing filled in. */
export function profileOf(changes: Partial<Profile> = {}): Required<Profile> {
	return {
		user_id: 'u1',
		display_name: null,
		aliases: [],
		birth_date: null,
		email: null,
		identifiers: [],
		numbers: [],
		...changes
	};
}

/** The rights of the areas whose verb is one of `verbs`. */
const areaRights = (...verbs: string[]): Right[] =>
	AREAS.flatMap(({ rights }) =>
		rights.filter(([, verb]) => verbs.includes(verb)).map(([right]) => right)
	);

const PRESETS: Record<NonNullable<Token['scope']>, Right[]> = {
	read: areaRights('count', 'read'),
	read_write: areaRights('count', 'read', 'write', 'upload'),
	upload: ['documents:upload']
};

/** The API token `scope`, named as its id, with the rights of that preset: it never expires and
 * was not used yet. */
export function tokenOf(
	scope: NonNullable<Token['scope']>,
	changes: Partial<Token> = {}
): Required<Token> {
	const { id = scope } = changes;
	return {
		id,
		name: id,
		scope,
		rights: PRESETS[scope],
		created_at: '2026-11-06T10:00:00Z',
		expires_at: null,
		last_used_at: null,
		...changes
	};
}

type PushDevice = components['schemas']['PushDeviceOut'];

/** A device entered for notifications in German, which no message has reached yet. */
export function pushDeviceOf(
	id: string,
	endpoint: string,
	changes: Partial<PushDevice> = {}
): PushDevice {
	return {
		id,
		name: 'Mac · Safari',
		locale: 'de',
		endpoint,
		created_at: '2026-12-01T09:00:00Z',
		last_success_at: null,
		...changes
	};
}
