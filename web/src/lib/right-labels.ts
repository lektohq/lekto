// The rights of API tokens and roles in words: beside their boxes (`TokensCard`), and in a reason
// that names one.
import { m } from '#lib/paraglide/messages.js';
import { OPERATION_LABEL } from '#lib/roles.ts';
import { AREAS, type AdminRight, type Area, type RoleRight, type Verb } from '#lib/token-rights.ts';
import { own } from '#lib/utils.ts';

export const AREA_LABELS: Record<Area, () => string> = {
	documents: m.token_area_documents,
	master_data: m.token_area_master_data,
	rules: m.token_area_rules,
	spaces: m.token_area_spaces,
	webhooks: m.token_area_webhooks,
	lenses: m.token_area_lenses,
	push: m.token_area_push,
	system: m.token_area_system
};

export const VERB_LABELS: Record<Verb, () => string> = {
	count: m.token_verb_count,
	read: m.token_verb_read,
	write: m.token_verb_write,
	upload: m.token_verb_upload
};

/** The rights that belong to no area: those of admins and those a role gives. */
const LABELS: Record<AdminRight | RoleRight, () => string> = {
	'admin:count_all': m.token_right_admin_count_all,
	'admin:documents_all': m.token_right_admin_documents_all,
	'admin:manage': m.token_right_admin_manage,
	'manage:contacts_create': m.token_right_manage_contacts_create,
	'manage:contacts': m.token_right_manage_contacts,
	'manage:document_types_create': m.token_right_manage_document_types_create,
	'manage:document_types': m.token_right_manage_document_types,
	'manage:tags_create': m.token_right_manage_tags_create,
	'manage:tags': m.token_right_manage_tags,
	'manage:fields_create': m.token_right_manage_fields_create,
	'manage:fields': m.token_right_manage_fields,
	...OPERATION_LABEL
};

/** A right by its name ("Dokumente: Ändern", "Kontakte pflegen", "Eingang"); one this UI does not
 * know yet by its code. */
export function rightLabel(right: string): string {
	for (const { area, rights } of AREAS)
		for (const [name, verb] of rights)
			if (name === right) return `${AREA_LABELS[area]()}: ${VERB_LABELS[verb]()}`;
	return own<() => string>(LABELS, right)?.() ?? right;
}
