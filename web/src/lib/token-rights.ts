import type { components } from '#lib/api/schema.ts';

/** A right an API token carries (`.knowledge/plans/token-rights.md`). */
export type Right = components['schemas']['TokenRight'];

/** What a right of an area lets do: the word beside its box. */
export type Verb = 'count' | 'read' | 'write' | 'upload';

/** The areas in the order the dialog shows them, each with its rights. */
export const AREAS = [
	{
		area: 'documents',
		rights: [
			['documents:count', 'count'],
			['documents:read', 'read'],
			['documents:write', 'write'],
			['documents:upload', 'upload']
		]
	},
	{
		area: 'master_data',
		rights: [
			['master_data:read', 'read'],
			['master_data:write', 'write']
		]
	},
	{
		area: 'rules',
		rights: [
			['rules:read', 'read'],
			['rules:write', 'write']
		]
	},
	{
		area: 'spaces',
		rights: [
			['spaces:read', 'read'],
			['spaces:write', 'write']
		]
	},
	{
		area: 'webhooks',
		rights: [
			['webhooks:read', 'read'],
			['webhooks:write', 'write']
		]
	},
	{
		area: 'lenses',
		rights: [
			['lenses:read', 'read'],
			['lenses:write', 'write']
		]
	},
	{
		area: 'push',
		rights: [
			['push:read', 'read'],
			['push:write', 'write']
		]
	},
	{
		area: 'system',
		rights: [
			['system:read', 'read'],
			['system:write', 'write']
		]
	}
] as const satisfies readonly { area: string; rights: readonly (readonly [Right, Verb])[] }[];

export type Area = (typeof AREAS)[number]['area'];

/** What admins alone may beyond a user, one by one; only for an admin's token. */
export const ADMIN_RIGHTS = [
	'admin:count_all',
	'admin:documents_all',
	'admin:manage'
] as const satisfies readonly Right[];

export type AdminRight = (typeof ADMIN_RIGHTS)[number];

/** The kinds of master data a role gives in two steps: creating, and maintaining (changing and
 * deleting, creating included). */
export const MANAGED_KINDS = [
	{ kind: 'contacts', create: 'manage:contacts_create', maintain: 'manage:contacts' },
	{
		kind: 'document_types',
		create: 'manage:document_types_create',
		maintain: 'manage:document_types'
	},
	{ kind: 'tags', create: 'manage:tags_create', maintain: 'manage:tags' },
	{ kind: 'fields', create: 'manage:fields_create', maintain: 'manage:fields' }
] as const satisfies readonly { kind: string; create: Right; maintain: Right }[];

export type ManagedKind = (typeof MANAGED_KINDS)[number]['kind'];

/** What a role gives beyond master data, each on its own. */
export const OPERATIONS = [
	'manage:intake',
	'manage:system',
	'manage:private_webhooks'
] as const satisfies readonly Right[];

export type Operation = (typeof OPERATIONS)[number];

/** The rights a role gives (`manage:…`): an admin holds them all, another user those of their
 * roles; a token carries only those its user holds. */
export const ROLE_RIGHTS = [
	...MANAGED_KINDS.flatMap(({ create, maintain }) => [create, maintain]),
	...OPERATIONS
] as const satisfies readonly Right[];

export type RoleRight = (typeof ROLE_RIGHTS)[number];

/** Every right of the areas. */
export const AREA_RIGHTS: readonly Right[] = AREAS.flatMap(({ rights }) =>
	rights.map(([right]) => right)
);

/** Whether `may` lets a user work on any kind of master data (the page "Master data"). */
export function managesMasterData(may: (right: Right) => boolean): boolean {
	return MANAGED_KINDS.some(({ create }) => may(create));
}

/** The right to create (`create`) or to maintain (`maintain`) master data of `kind`. */
export function managed(kind: ManagedKind, step: 'create' | 'maintain'): Right {
	const found = MANAGED_KINDS.find((item) => item.kind === kind)!;
	return found[step];
}

/** The kind of master data a tag of `scope` goes with: a contact group with the contacts, a type
 * group with the document types, a topic with the tags. */
export function tagKind(scope: components['schemas']['TagScope']): ManagedKind {
	if (scope === 'contact') return 'contacts';
	if (scope === 'document_type') return 'document_types';
	return 'tags';
}
