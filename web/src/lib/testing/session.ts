import type { components } from '#lib/api/schema.ts';
import { session, type Right } from '#lib/session.svelte.ts';
import { fullUserOf } from '#lib/testing/users.ts';
import { ADMIN_RIGHTS, AREAS, MANAGED_KINDS, ROLE_RIGHTS } from '#lib/token-rights.ts';

type SessionOut = components['schemas']['SessionOut'];
type User = Required<SessionOut['user']>;
type Role = User['role'];
type Me = components['schemas']['Me'];

/** Every right of the areas: what each user has. */
const AREA_RIGHTS: readonly Right[] = AREAS.flatMap(({ rights }) => rights.map(([right]) => right));

/** The answer of a sign-in with a password: John Doe, or `user` where a test tells them apart. */
export function sessionOf(user: Partial<User> = {}): SessionOut {
	return {
		user: fullUserOf(user),
		method: 'password',
		expires_at: '2026-10-18T12:00:00Z',
		csrf_token: 'token'
	};
}

/**
 * Signs a user in for a test, as the answer of a sign-in with a password does: John Doe with the
 * role, or the user with this id and name where a test tells users apart; with the rights
 * `GET /auth/me` names, an admin all, a user those of the areas and `roles` (rights of roles, the
 * right to maintain a kind of master data with the one to create it).
 * `session.clear()` signs out.
 */
export function signIn(
	role: Role = 'user',
	who: { id?: string; username?: string; roles?: readonly Right[] } = {}
): void {
	session.start(sessionOf({ id: who.id ?? 'u1', username: who.username ?? 'john', role }));
	session.rights = new Set(
		role === 'admin'
			? [...AREA_RIGHTS, ...ROLE_RIGHTS, ...ADMIN_RIGHTS]
			: [...AREA_RIGHTS, ...withCreating(who.roles ?? [])]
	);
}

/** `rights` with what they include: who maintains a kind of master data may create it. */
function withCreating(rights: readonly Right[]): Right[] {
	const created = MANAGED_KINDS.filter(({ maintain }) => rights.includes(maintain));
	return [...rights, ...created.map(({ create }) => create)];
}

/** The answer of `GET /api/v1/auth/me` for a session with a password: John Doe, or `user` where a
 * test tells them apart, no second factor, no link of the shortcut. */
export function meOf(overrides: Omit<Partial<Me>, 'user'> & { user?: Partial<User> } = {}): Me {
	const { user, ...rest } = overrides;
	return {
		user: fullUserOf(user),
		authenticated_with: 'session',
		csrf_token: 'token',
		session_expires_at: '2026-10-18T12:00:00Z',
		token_scope: null,
		rights: [],
		has_password: true,
		totp_enabled: false,
		linked_accounts: [],
		lekto_version: '0.8.0',
		api_version: '0.5',
		instance_id: 'instance-1',
		currency: 'EUR',
		shortcut_url: null,
		preferences: { character_keys: true },
		...rest
	};
}
