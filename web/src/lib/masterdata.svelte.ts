/**
 * Contacts, document types, tags, fields and spaces, as the pickers and filters need them,
 * loaded in full, once per page that needs them.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { editableSpaces, handOverTargets } from '#lib/permissions.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';

export type Contact = components['schemas']['ContactOut'];
export type DocumentType = components['schemas']['DocumentTypeOut'];
/** What every kind of master data has. */
export type MasterData = Pick<Contact, 'id' | 'name' | 'created_at' | 'document_count'>;
export type Tag = components['schemas']['TagOut'];
export type TagScope = components['schemas']['TagScope'];
export type FieldDefinition = components['schemas']['FieldOut'];
export type Space = components['schemas']['SpaceOut'];
/** A space as the rules of the intake see it, whoever's it is: its name and who edits it. */
export type IntakeSpace = components['schemas']['IntakeSpaceOut'];
export type UserName = components['schemas']['UserOut'];

export interface Lookup {
	contacts: Contact[];
	documentTypes: DocumentType[];
	/** Of every scope: document tags, contact groups, type groups. */
	tags: Tag[];
	fields: FieldDefinition[];
	spaces: Space[];
	users: UserName[];
	/** The webhooks the caller sees (their own; an admin's: everybody's), where a page loaded
	 * them (the rule pages). */
	webhooks?: WebhookName[];
	/** The mailboxes, for an admin on the rule pages (for a document rule's mail conditions),
	 * with the keywords their folders know. */
	mailboxes?: { id: string; name: string; keywords: string[] }[];
	/** The intake folders, for an admin on the rule pages (for a document rule's folder
	 * conditions). */
	folders?: { id: string; name: string }[];
}

/** No master data: while a page's has not loaded. */
export const NO_LOOKUP: Lookup = {
	contacts: [],
	documentTypes: [],
	tags: [],
	fields: [],
	spaces: [],
	users: []
};

/** A webhook as a rule names it. */
export interface WebhookName {
	id: string;
	name: string;
	owner_id: string;
}

/** The master data; the spaces follow the reach of the lists (`scope`): an admin gets every
 * space only with "Alle Nutzer einbeziehen", otherwise the ones they are a member of, like
 * everyone. A page that keeps it loads it again when the reach changes. */
export async function loadLookup(): Promise<Lookup> {
	const [contacts, documentTypes, tags, fields, spaces, users] = await Promise.all([
		unwrap(api.GET('/api/v1/contacts')),
		unwrap(api.GET('/api/v1/document-types')),
		unwrap(api.GET('/api/v1/tags')),
		unwrap(api.GET('/api/v1/fields')),
		unwrap(api.GET('/api/v1/spaces', { params: { query: { all_users: scope.query } } })),
		unwrap(api.GET('/api/v1/users'))
	]);
	return { contacts, documentTypes, tags, fields, spaces, users };
}

/** The master data with the webhooks the caller sees, for the rule pages. */
export async function loadRuleLookup(): Promise<Lookup> {
	const [lookup, webhooks, mailboxes, folders] = await Promise.all([
		loadLookup(),
		unwrap(api.GET('/api/v1/webhooks')),
		session.may('manage:intake') ? unwrap(api.GET('/api/v1/mailboxes')) : Promise.resolve([]),
		session.may('manage:intake') ? unwrap(api.GET('/api/v1/intake-folders')) : Promise.resolve([])
	]);
	return {
		...lookup,
		webhooks: webhooks.map(({ id, name, owner_id }) => ({ id, name, owner_id })),
		mailboxes: mailboxes.map(({ id, name, status }) => ({
			id,
			name,
			keywords: status.keywords
		})),
		folders: folders.map(({ id, name }) => ({ id, name }))
	};
}

const indexes = new WeakMap<readonly { id: string }[], ReadonlyMap<string, { id: string }>>();

/** The entries of a list of master data by id, built once per list. A list loaded anew
 * (`loadLookup`) gets an index of its own. */
export function byId<T extends { id: string }>(list: readonly T[]): ReadonlyMap<string, T> {
	let index = indexes.get(list) as ReadonlyMap<string, T> | undefined;
	if (!index) {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		index = new Map(list.map((entry) => [entry.id, entry]));
		indexes.set(list, index);
	}
	return index;
}

/** The fields that apply to a document type: global ones and those listed for it. */
export function fieldsFor(
	fields: readonly FieldDefinition[],
	documentTypeId: string | null
): FieldDefinition[] {
	return fields.filter(
		(field) =>
			field.document_type_ids === null ||
			(documentTypeId !== null && field.document_type_ids.includes(documentTypeId))
	);
}

/** A space's name; a personal space is "Personal" for its user and its user's name for others. */
export function spaceLabel(
	space: Pick<Space, 'name' | 'personal_of'>,
	users: readonly UserName[],
	me: string | undefined
): string {
	if (space.personal_of === null) return space.name;
	if (space.personal_of === me) return m.space_personal();
	return userName(users, space.personal_of);
}

/** A user's name by id (`userLabel`); "unknown" for one the list lacks. */
export function userName(users: readonly UserName[], id: string | null | undefined): string {
	const user = id ? byId(users).get(id) : undefined;
	return user ? userLabel(user) : m.user_unknown();
}

/** Who a user is, as `userLabel` and `userChoice` name them. */
type Named = {
	username: string;
	display_name?: string | null;
	deleted_at?: string | null;
	active?: boolean;
};

/** How a user is shown: their display name, else their username; a deleted user's with
 * "(gelöscht)" after it, where the history names them. */
export function userLabel(user: Named): string {
	return deletedMark(user, user.display_name ?? user.username);
}

/** How a user is offered for a choice (a member, a hand-over, whose number): the display name
 * with the username beside it where they differ ("Jane Doe (erika)"). A choice offers active
 * users; a deleted or deactivated one stands there only as the choice made before, with
 * "(gelöscht)" or "(deaktiviert)" after it. */
export function userChoice(user: Named): string {
	const shown = user.display_name ?? user.username;
	const name =
		shown.toLowerCase() === user.username.toLowerCase() ? shown : `${shown} (${user.username})`;
	if (user.deleted_at) return m.user_deleted_name({ name });
	return user.active === false ? m.user_deactivated_name({ name }) : name;
}

/** The users a choice offers, as `userChoice` names them: the active ones, and of the others
 * those in `named`, the choices made before. */
export function userChoices(
	users: readonly (Named & { id: string })[],
	named: readonly (string | null | undefined)[] = []
): { value: string; label: string }[] {
	return users
		.filter((user) => user.active !== false || named.includes(user.id))
		.map((user) => ({ value: user.id, label: userChoice(user) }));
}

function deletedMark(user: Named, name: string): string {
	return user.deleted_at ? m.user_deleted_name({ name }) : name;
}

/** The user whose personal space `spaceId` is, as far as `users` tell. */
export function holderOf(users: readonly UserName[], spaceId: string): UserName | undefined {
	return users.find((user) => user.personal_space_id === spaceId);
}

/**
 * A space as the caller names it: by its label if they see it; another user's personal space,
 * which they need not see, by that user ("Personal" for their own); a space they cannot tell
 * by `unseen`.
 */
export function spaceNameFor(
	spaceId: string,
	lookup: Pick<Lookup, 'spaces' | 'users'> | null,
	me: string | undefined,
	unseen: string = m.space_unseen()
): string {
	if (!lookup) return unseen;
	const space = byId(lookup.spaces).get(spaceId);
	if (space) return spaceLabel(space, lookup.users, me);
	const holder = holderOf(lookup.users, spaceId);
	if (holder) return holder.id === me ? m.space_personal() : userLabel(holder);
	return unseen;
}

/** The name of a space the caller is no member of (an admin sees every space), for a badge on a
 * document lying there; null for the caller's own spaces. */
export function foreignSpace(
	spaceId: string,
	lookup: Pick<Lookup, 'spaces' | 'users'> | null,
	me: string | undefined
): string | null {
	const space = lookup ? byId(lookup.spaces).get(spaceId) : undefined;
	if (!space || space.members.some((member) => member.user_id === me)) return null;
	return spaceLabel(space, lookup?.users ?? [], me);
}

/** What a listed document's card or row names (`DocumentCard`, `DocumentRow`): its contact and
 * type, by the indexes of the lists (`byId`), and for an admin the space it stands in when they
 * are no member of it. */
export function documentParts(
	document: { contact_id?: string | null; document_type_id?: string | null; space_id: string },
	lookup: Lookup | null,
	me: string | undefined
): {
	contact: Lookup['contacts'][number] | undefined;
	kind: Lookup['documentTypes'][number] | undefined;
	foreign: string | null;
} {
	return {
		contact:
			lookup && document.contact_id ? byId(lookup.contacts).get(document.contact_id) : undefined,
		kind:
			lookup && document.document_type_id
				? byId(lookup.documentTypes).get(document.document_type_id)
				: undefined,
		foreign: foreignSpace(document.space_id, lookup, me)
	};
}

/** The spaces a document goes to, as options: those the caller edits, then the other users'
 * personal spaces, as a hand-over ("Hand over to Erika"), first those they edit too. */
export function spaceOptions(
	spaces: readonly Space[],
	users: readonly UserName[],
	user: { id: string; role?: UserName['role'] } | null
): { value: string; label: string }[] {
	const editable = editableSpaces(spaces);
	const offered = editable.map((space) => space.id);
	const others = (space: Space) => space.personal_of !== null && space.personal_of !== user?.id;
	const handOver = (id: string, holder: UserName | undefined) => ({
		value: id,
		label: m.move_hand_over({ name: holder ? userChoice(holder) : m.user_unknown() })
	});
	return [
		...editable
			.filter((space) => !others(space))
			.map((space) => ({ value: space.id, label: spaceLabel(space, users, user?.id) })),
		...editable.filter(others).map((space) =>
			handOver(
				space.id,
				users.find((each) => each.id === space.personal_of)
			)
		),
		...handOverTargets(users, user)
			.filter((other) => !offered.includes(other.personal_space_id))
			.map((other) => handOver(other.personal_space_id, other))
	];
}
