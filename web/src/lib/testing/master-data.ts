/** Builders of master data for tests, in the form the API sends it: what a test does not give
 * is empty, none or false. */
import type {
	Contact,
	DocumentType,
	FieldDefinition,
	IntakeSpace,
	Lookup,
	Space,
	Tag,
	UserName
} from '#lib/masterdata.svelte.ts';
import type { IdentifierOut } from '#lib/identifiers.ts';
import type { Proposal } from '#lib/proposals.ts';

/** What a test gives of a thing: its id, and what it is about. */
type Member = Required<Space['members'][number]>;
type Given<T extends { id: string }> = Pick<T, 'id'> & Partial<T>;

const CREATED = '2026-10-01T08:00:00Z';

/** A contact without aliases, identifiers, groups, topics or logo. */
export function contactOf(overrides: Partial<Contact> = {}): Required<Contact> {
	return {
		id: 'contact-1',
		name: 'Muster Stadtwerke',
		created_at: CREATED,
		document_count: null,
		aliases: [],
		identifiers: [],
		group_ids: [],
		topic_ids: [],
		logo: null,
		logo_failure: null,
		version: 1,
		...overrides
	};
}

/** An identifier set by hand, of no topic and no user. */
export function identifierOf(
	kind: IdentifierOut['kind'],
	value: string,
	changes: Partial<IdentifierOut> = {}
): Required<IdentifierOut> {
	return { kind, value, source: 'manual', topic_id: null, user_id: null, ...changes };
}

/** A document type without description, title pattern, groups or icon; its key its id's. */
export function documentTypeOf(given: Given<DocumentType>): Required<DocumentType> {
	return {
		name: given.id,
		key: given.id,
		created_at: CREATED,
		document_count: null,
		description: null,
		title_pattern: null,
		group_ids: [],
		icon: null,
		relation_target: false,
		retention: null,
		...given
	};
}

/** A tag of the documents at the top, set by hand and by rules, shown. */
export function tagOf(given: Given<Tag>): Required<Tag> {
	const name = given.name ?? given.id;
	return {
		name,
		created_at: CREATED,
		document_count: null,
		contact_count: null,
		document_type_count: null,
		scope: 'document',
		parent_id: null,
		path: [name],
		assignment: 'auto',
		shown: true,
		icon: null,
		color: null,
		closed_at: null,
		closed: false,
		retention: null,
		...given
	};
}

/** A tag by its path from the top, below the tag `parent`. */
export function tagAt(
	id: string,
	path: string[],
	parent: string | null = null,
	given: Partial<Tag> = {}
): Tag {
	return tagOf({ id, path, name: path[path.length - 1], parent_id: parent, ...given });
}

/** A field of text for every type, not required. */
export function fieldOf(given: Given<FieldDefinition>): Required<FieldDefinition> {
	return {
		name: given.id,
		key: given.id,
		data_type: 'text',
		document_type_ids: null,
		choices: [],
		required: false,
		required_document_type_ids: [],
		description: null,
		assignment: 'auto',
		template: null,
		document_count: null,
		position: 0,
		created_at: CREATED,
		...given
	};
}

/** A member of a space who edits, by their name; who is no longer active: `active: false`. */
export function memberOf(user_id: string, changes: Partial<Member> = {}): Member {
	return { user_id, username: user_id, display_name: null, role: 'edit', active: true, ...changes };
}

/** A shared space the caller edits, without members. */
export function spaceOf(given: Given<Space>): Space {
	return {
		name: given.id,
		personal_of: null,
		description: null,
		role: 'edit',
		members: [],
		created_at: CREATED,
		version: 1,
		...given
	};
}

/** A shared space as the rules of the intake see it, which nobody edits yet. */
export function intakeSpaceOf(given: Given<IntakeSpace>): IntakeSpace {
	return { name: given.id, personal_of: null, editors: [], ...given };
}

/** A user by their name; what is null, the list of the users leaves out. */
export function userOf(given: Given<UserName>): UserName {
	return { username: given.id, active: true, ...given };
}

/** The master data of a page; each list empty unless given, each thing as the API sends it. */
export function lookupOf(
	given: {
		contacts?: Partial<Contact>[];
		documentTypes?: Given<DocumentType>[];
		tags?: Given<Tag>[];
		fields?: Given<FieldDefinition>[];
		spaces?: Given<Space>[];
		users?: Given<UserName>[];
	} & Pick<Lookup, 'webhooks' | 'mailboxes' | 'folders'> = {}
): Lookup {
	const { contacts, documentTypes, tags, fields, spaces, users, ...rest } = given;
	return {
		contacts: (contacts ?? []).map(contactOf),
		documentTypes: (documentTypes ?? []).map(documentTypeOf),
		tags: (tags ?? []).map(tagOf),
		fields: (fields ?? []).map(fieldOf),
		spaces: (spaces ?? []).map(spaceOf),
		users: (users ?? []).map(userOf),
		...rest
	};
}

/** The caller of `householdOf`: edits their own space and the shared one. */
export const JOHN = 'user-1';
/** The other person of `householdOf`: reads the shared space. */
export const ERIKA = 'user-2';
/** The shared space of `householdOf`. */
export const HOME = 'space-1';
/** John's personal space. */
export const JOHNS = 'space-2';
/** Erika's personal space, which John does not see: no list of his names it. */
export const ERIKAS = 'space-3';

/** The master data as John sees them in a household of two: his personal space and the shared
 * one, "Haushalt", which he edits and Erika reads (`erika`, shown as "Jane Doe"). `given` holds
 * the other lists. */
export function householdOf(
	given: Omit<Parameters<typeof lookupOf>[0], 'spaces' | 'users'> = {}
): Lookup {
	const john = memberOf(JOHN, { username: 'john' });
	const erika = memberOf(ERIKA, { username: 'erika', display_name: 'Jane Doe', role: 'read' });
	return lookupOf({
		...given,
		spaces: [
			{ id: JOHNS, name: 'Personal', personal_of: JOHN, members: [john] },
			{ id: HOME, name: 'Haushalt', members: [john, erika] }
		],
		users: [
			{ id: JOHN, username: 'john', role: 'user', personal_space_id: JOHNS },
			{
				id: ERIKA,
				username: 'erika',
				display_name: 'Jane Doe',
				role: 'user',
				personal_space_id: ERIKAS
			}
		]
	});
}

/** An open proposal of a contact for one document, made by `u2`; who decides it may read it. */
export function proposalOf(overrides: Partial<Proposal> = {}): Proposal {
	return {
		id: 'proposal-1',
		kind: 'contact',
		name: 'Muster Verkehrsbetriebe',
		status: 'open',
		documents: [
			{
				document_id: 'd1',
				title: 'Rechnung Nr. 2026-0315',
				proposed_by: 'u2',
				proposed_at: '2026-12-18T09:00:00Z'
			}
		],
		documents_hidden: 0,
		proposed_by: ['u2'],
		created_at: '2026-12-18T09:00:00Z',
		proposed_at: '2026-12-18T09:00:00Z',
		decided_at: null,
		decided_by: null,
		note: '',
		made_id: null,
		exists: null,
		...overrides
	};
}
