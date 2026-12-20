/** Create, change and delete for the simple kinds of master data: contacts, document types
 * and the tags of each scope (document tags, contact groups, type groups, topics).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`. */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { IdentifierIn, IdentifierOut } from '#lib/identifiers.ts';
import { logoFetching } from '#lib/logos.ts';
import type {
	Contact,
	FieldDefinition,
	MasterData,
	Tag,
	TagScope
} from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Period } from '#lib/resubmission.ts';
import type { Right } from '#lib/session.svelte.ts';
import { managed, tagKind, type ManagedKind } from '#lib/token-rights.ts';

/** What the API takes of master data (`tests/api-limits.test.ts` holds them to `openapi.json`). */
export const MASTER_LIMITS = {
	name: 200,
	description: 300,
	alias: 200,
	aliases: 100,
	titlePattern: 500,
	position: { min: -9999, max: 9999 }
} as const;

export type TagKind = 'tags' | 'contact-groups' | 'type-groups' | 'topics';
export type SimpleKind = 'contacts' | 'document-types' | TagKind;

/** The scope of the tags of each tag kind. */
export const TAG_KINDS: Record<TagKind, TagScope> = {
	tags: 'document',
	'contact-groups': 'contact',
	'type-groups': 'document_type',
	topics: 'topic'
};

export function isTagKind(kind: string): kind is TagKind {
	return Object.hasOwn(TAG_KINDS, kind);
}

/** The tag kind of `scope`. */
export function kindOfScope(scope: TagScope): TagKind {
	return (Object.keys(TAG_KINDS) as TagKind[]).find((kind) => TAG_KINDS[kind] === scope) ?? 'tags';
}

/** A contact's aliases and groups, a document type's description and groups, a tag's place
 * in its tree. */
export type Extra = 'aliases' | 'description' | 'tag';

/** One item as listed: contacts carry aliases, identifiers, groups, topics and their logo,
 * document types a description, groups and an icon, tags their scope, parent, path, icon and
 * colour. */
export type Item = MasterData & {
	aliases?: string[];
	identifiers?: IdentifierOut[];
	description?: string | null;
	title_pattern?: string | null;
	/** A document type others refer to by a contract or customer number. */
	relation_target?: boolean;
	group_ids?: string[];
	topic_ids?: string[];
	scope?: Tag['scope'];
	parent_id?: string | null;
	path?: string[];
	assignment?: Tag['assignment'];
	shown?: boolean;
	/** When a document tag was closed itself, and whether it counts as closed (below one too). */
	closed_at?: string | null;
	closed?: boolean;
	icon?: string | null;
	color?: string | null;
	/** The retention period of a document type, a type group or a document tag; null: none. */
	retention?: Period | null;
	logo?: Contact['logo'];
	logo_failure?: Contact['logo_failure'];
	/** A contact's version: saving passes it, and the API refuses a change of one changed
	 * meanwhile (409). */
	version?: number;
	/** With `ListOptions.counts`: how many documents (in the scope) have it. */
	document_count?: number | null;
	/** With `ListOptions.counts`: the contacts of a contact group or topic, the document types
	 * of a type group. */
	contact_count?: number | null;
	document_type_count?: number | null;
};

/** A list may count the documents of each item, within the caller's reach or of all users. */
export interface ListOptions {
	counts?: boolean;
	allUsers?: boolean;
}

const listQuery = (options: ListOptions = {}) => ({
	params: {
		query: {
			document_counts: options.counts || undefined,
			all_users: options.allUsers || undefined
		}
	}
});

/** What a dialog edits: the name and, by kind, aliases and identifiers or a description. */
export interface Values {
	name: string;
	aliases: string[];
	identifiers: IdentifierIn[];
	rejected_identifiers: IdentifierIn[];
	description: string | null;
	title_pattern: string | null;
	/** Whether documents refer to those of the document type by a contract or customer number. */
	relation_target: boolean;
	/** A document type's fields, global ones aside; null where they do not change. */
	fields: { id: string; required: boolean }[] | null;
	/** The groups of a contact or a document type. */
	group_ids: string[];
	/** The topics a contact enables. */
	topic_ids: string[];
	/** A tag's parent, how it is set, whether documents show it. */
	parent_id: string | null;
	assignment: Tag['assignment'];
	shown: boolean;
	/** Close a document tag (true) or open it again (false); null leaves it. */
	closed: boolean | null;
	/** The icon of a tag or a document type, the colour of a tag; null: none. */
	icon: string | null;
	color: string | null;
	/** A tag's scope (chosen for a new one); null for the other kinds. */
	scope: TagScope | null;
	/** The retention period of a document type, a type group or a document tag (null: none);
	 * left out where it does not change. */
	retention?: Period | null;
}

export interface KindOps {
	title: () => string;
	add: () => string;
	extra: Extra;
	/** The parameter of the document view that filters by an item. */
	filter: 'contact' | 'type' | 'tag' | 'contact_group' | 'type_group' | 'topic';
	list(options?: ListOptions): Promise<Item[]>;
	get(id: string): Promise<Item>;
	/** `made.fromDocument`: made from that document's review (contacts, types), which judging
	 * again what proposed its name spares; `made.fromProposal`: made from that proposal
	 * (contacts, types, document tags), which it settles. */
	create(values: Values, made?: Made): Promise<Item>;
	/** `version`: the one read, for the kinds that check it (contacts). */
	change(id: string, values: Values, version?: number): Promise<unknown>;
	remove(id: string): Promise<unknown>;
}

const path = (id: string) => ({ params: { path: { id } } });

/** What a new item is made from: a document's review, a proposal. */
export interface Made {
	fromDocument?: string | null;
	fromProposal?: string | null;
}

export const KINDS: Record<SimpleKind, KindOps> = {
	contacts: {
		title: m.master_contacts,
		add: m.master_add_contact,
		extra: 'aliases',
		filter: 'contact',
		list: (options) => unwrap(api.GET('/api/v1/contacts', listQuery(options))),
		get: (id) => unwrap(api.GET('/api/v1/contacts/{id}', path(id))),
		create: ({ name, aliases, identifiers, group_ids, topic_ids }, made) =>
			unwrap(
				api.POST('/api/v1/contacts', {
					body: {
						name,
						aliases,
						identifiers,
						group_ids,
						topic_ids,
						from_document_id: made?.fromDocument ?? null,
						from_proposal_id: made?.fromProposal ?? null
					}
				})
			),
		change: (
			id,
			{ name, aliases, identifiers, rejected_identifiers, group_ids, topic_ids },
			version
		) =>
			unwrap(
				api.PATCH('/api/v1/contacts/{id}', {
					...path(id),
					body: { name, aliases, identifiers, rejected_identifiers, group_ids, topic_ids, version }
				})
			),
		remove: (id) => unwrap(api.DELETE('/api/v1/contacts/{id}', path(id)))
	},
	'document-types': {
		title: m.master_types,
		add: m.master_add_type,
		extra: 'description',
		filter: 'type',
		list: (options) => unwrap(api.GET('/api/v1/document-types', listQuery(options))),
		get: (id) => unwrap(api.GET('/api/v1/document-types/{id}', path(id))),
		// With its fields, in one request: all or nothing.
		create: (
			{ name, description, title_pattern, relation_target, group_ids, icon, fields, retention },
			made
		) =>
			unwrap(
				api.POST('/api/v1/document-types', {
					body: {
						name,
						description,
						title_pattern,
						relation_target,
						group_ids,
						icon,
						retention: retention ?? null,
						fields: (fields ?? []).map(({ id, required }) => ({ field_id: id, required })),
						from_document_id: made?.fromDocument ?? null,
						from_proposal_id: made?.fromProposal ?? null
					}
				})
			),
		change: (
			id,
			{ name, description, title_pattern, relation_target, group_ids, icon, retention }
		) =>
			unwrap(
				api.PATCH('/api/v1/document-types/{id}', {
					...path(id),
					body: {
						name,
						description,
						title_pattern,
						relation_target,
						group_ids,
						icon,
						...(retention === undefined ? {} : { retention })
					}
				})
			),
		remove: (id) => unwrap(api.DELETE('/api/v1/document-types/{id}', path(id)))
	},
	tags: tagOps('tags', m.master_document_tags, m.master_add_document_tag, 'tag'),
	'contact-groups': tagOps(
		'contact-groups',
		m.master_contact_groups,
		m.master_add_contact_group,
		'contact_group'
	),
	'type-groups': tagOps('type-groups', m.master_type_groups, m.master_add_type_group, 'type_group'),
	topics: tagOps('topics', m.master_topics, m.master_add_topic, 'topic')
};

/** The tags of one scope; the assignment is sent for document tags and topics only. */
function tagOps(
	kind: TagKind,
	title: () => string,
	add: () => string,
	filter: KindOps['filter']
): KindOps {
	const scope = TAG_KINDS[kind];
	const assigned = (assignment: Tag['assignment']) =>
		scope === 'document' || scope === 'topic' ? { assignment } : {};
	// A document tag and a type group keep their documents for a period; left out, it stays.
	const kept = (retention: Period | null | undefined) =>
		retention !== undefined && (scope === 'document' || scope === 'document_type')
			? { retention }
			: {};
	return {
		title,
		add,
		extra: 'tag',
		filter,
		list: (options) =>
			unwrap(
				api.GET('/api/v1/tags', {
					params: { query: { ...listQuery(options).params.query, scope } }
				})
			),
		get: (id) => unwrap(api.GET('/api/v1/tags/{id}', path(id))),
		// A document tag may settle a proposal; no other scope is proposed.
		create: ({ name, parent_id, assignment, shown, icon, color, retention }, made) =>
			unwrap(
				api.POST('/api/v1/tags', {
					body: {
						name,
						scope,
						parent_id,
						shown,
						icon,
						color,
						...assigned(assignment),
						...kept(retention),
						...(scope === 'document' && made?.fromProposal
							? { from_proposal_id: made.fromProposal }
							: {})
					}
				})
			),
		change: (id, { name, parent_id, assignment, shown, closed, icon, color, retention }) =>
			unwrap(
				api.PATCH('/api/v1/tags/{id}', {
					...path(id),
					body: {
						name,
						parent_id,
						shown,
						icon,
						color,
						...assigned(assignment),
						...kept(retention),
						...(closed === null ? {} : { closed })
					}
				})
			),
		remove: (id) => unwrap(api.DELETE('/api/v1/tags/{id}', path(id)))
	};
}

/** The kind of master data a role gives `kind` with (`token-rights.ts`): a tag by its scope. */
export function managedKindOf(kind: SimpleKind | 'fields'): ManagedKind {
	if (kind === 'contacts') return 'contacts';
	if (kind === 'document-types') return 'document_types';
	if (kind === 'fields') return 'fields';
	return tagKind(TAG_KINDS[kind]);
}

/** The right to create (`create`) or maintain master data of `kind`. */
export function rightOf(kind: SimpleKind | 'fields', step: 'create' | 'maintain'): Right {
	return managed(managedKindOf(kind), step);
}

/** What a dialog of `kind` reads besides the item: every tag; the fields where a document type
 * shows them or a period counts from a date field (a document type, a document tag, a type
 * group, a new tag of a kind not yet chosen), else null; whether logos can be fetched, for a
 * contact. */
export async function loadLookups(
	kind: SimpleKind | 'any-tag'
): Promise<{ tags: Tag[]; fields: FieldDefinition[] | null; fetching: boolean }> {
	const withFields =
		kind === 'document-types' || kind === 'tags' || kind === 'type-groups' || kind === 'any-tag';
	const [tags, fields, fetching] = await Promise.all([
		unwrap(api.GET('/api/v1/tags')),
		withFields ? unwrap(api.GET('/api/v1/fields')) : null,
		kind === 'contacts' ? logoFetching() : false
	]);
	return { tags, fields, fetching };
}
