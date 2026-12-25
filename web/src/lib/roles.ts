// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.

import type { components } from '#lib/api/schema.ts';
import { carried } from '#lib/entries.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import {
	MANAGED_KINDS,
	OPERATIONS,
	ROLE_RIGHTS,
	type ManagedKind,
	type Operation,
	type Right
} from '#lib/token-rights.ts';

export type Role = components['schemas']['RoleOut'];

/** The longest name of a role the API takes. */
export const ROLE_NAME_MAX = 100;

/** How far a role reaches into a kind of master data: not at all, creating, or maintaining
 * (changing and deleting, creating included). */
export type Level = 'none' | 'create' | 'maintain';

export const LEVELS: readonly Level[] = ['none', 'create', 'maintain'];

/** The names of the levels and of what a role gives, as the role's dialog and line show them. */
export const LEVEL_LABEL: Record<Level, () => string> = {
	none: m.role_level_none,
	create: m.role_level_create,
	maintain: m.role_level_maintain
};

export const KIND_LABEL: Record<ManagedKind, () => string> = {
	contacts: m.role_kind_contacts,
	document_types: m.role_kind_document_types,
	tags: m.role_kind_tags,
	fields: m.role_kind_fields
};

/** The kinds as a role's line names them, within a sentence ("Kontakte und Typen pflegen"). */
const KIND_WORD: Record<ManagedKind, () => string> = {
	contacts: m.role_word_contacts,
	document_types: m.role_word_document_types,
	tags: m.role_word_tags,
	fields: m.role_word_fields
};

/** The note of an editor that only shows an item of `kind`: who may change it. */
export function readOnlyNote(kind: ManagedKind): string {
	return m.master_read_only({ kinds: KIND_WORD[kind]() });
}

export const OPERATION_LABEL: Record<Operation, () => string> = {
	'manage:intake': m.role_op_intake,
	'manage:system': m.role_op_system,
	'manage:private_webhooks': m.role_op_private_webhooks
};

/** What each operation lets do, in the line under its name. */
export const OPERATION_LINE: Record<Operation, () => string> = {
	'manage:intake': m.role_op_intake_line,
	'manage:system': m.role_op_system_line,
	'manage:private_webhooks': m.role_op_private_webhooks_line
};

/** An operation with its line, where there is one text for both. */
export function operationText(operation: Operation): string {
	return `${OPERATION_LABEL[operation]()}: ${OPERATION_LINE[operation]()}`;
}

/** How far `rights` reach into `kind`: maintaining wins over creating. */
export function levelOf(rights: readonly Right[], kind: ManagedKind): Level {
	const { create, maintain } = MANAGED_KINDS.find((item) => item.kind === kind)!;
	if (rights.includes(maintain)) return 'maintain';
	if (rights.includes(create)) return 'create';
	return 'none';
}

/** The rights in the order of `ROLE_RIGHTS`, each once: what a role sends. */
function ordered(rights: Iterable<Right>): Right[] {
	const chosen = new Set(rights);
	return ROLE_RIGHTS.filter((right) => chosen.has(right));
}

/** `rights` with `kind` at `level`; maintaining stands alone, since it includes creating. */
export function withLevel(rights: readonly Right[], kind: ManagedKind, level: Level): Right[] {
	const { create, maintain } = MANAGED_KINDS.find((item) => item.kind === kind)!;
	const rest = rights.filter((right) => right !== create && right !== maintain);
	if (level === 'create') rest.push(create);
	if (level === 'maintain') rest.push(maintain);
	return ordered(rest);
}

/** `rights` with `operation` given (`on`) or not. */
export function withOperation(
	rights: readonly Right[],
	operation: Operation,
	on: boolean
): Right[] {
	const rest = rights.filter((right) => right !== operation);
	if (on) rest.push(operation);
	return ordered(rest);
}

/** What a person changed of a role since they opened it (`before`), and only that: its rights and
 * its members carried over to what they are `now`, so that nobody has again what was taken from
 * them meanwhile. */
export function roleChanges(
	before: Role,
	after: Pick<Role, 'name' | 'rights' | 'members'>,
	now: Role
): components['schemas']['RolePatch'] {
	const same = <T>(some: readonly T[], others: readonly T[]) =>
		some.length === others.length && some.every((item) => others.includes(item));
	const rights = () =>
		MANAGED_KINDS.reduce<Right[]>(
			(all, { kind }) => withLevel(all, kind, levelOf(all, kind)),
			carried(before.rights, after.rights, now.rights)
		);
	return {
		...(after.name === before.name ? {} : { name: after.name }),
		...(same(after.rights, before.rights) ? {} : { rights: rights() }),
		...(same(after.members, before.members)
			? {}
			: { members: carried(before.members, after.members, now.members) })
	};
}

/** What a role gives, in one line: "Kontakte und Typen pflegen · Felder anlegen · Eingang";
 * nothing, it says so. */
export function roleSummary(rights: readonly Right[]): string {
	const at = (level: Level) =>
		MANAGED_KINDS.filter(({ kind }) => levelOf(rights, kind) === level).map(({ kind }) =>
			KIND_WORD[kind]()
		);
	const maintained = at('maintain');
	const created = at('create');
	const parts = [
		maintained.length > 0 ? m.role_summary_maintain({ kinds: formatList(maintained) }) : null,
		created.length > 0 ? m.role_summary_create({ kinds: formatList(created) }) : null,
		...OPERATIONS.filter((operation) => rights.includes(operation)).map((operation) =>
			OPERATION_LABEL[operation]()
		)
	].filter((part) => part !== null);
	return parts.length > 0 ? parts.join(' · ') : m.role_no_rights();
}

/** The names of the roles `ids` names, in the order of `roles` (by name); an unknown one is left
 * out. */
export function roleNames(roles: readonly Role[], ids: readonly string[]): string[] {
	return roles.filter((role) => ids.includes(role.id)).map((role) => role.name);
}
