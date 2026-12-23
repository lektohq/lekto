/**
 * What the UI offers. The API checks every call; these rules only keep the UI from showing
 * actions it would reject, and from hiding ones it allows. They follow the endpoint descriptions
 * in `openapi.json`: rights hang on the space a document lies in, as the caller's role there
 * (`read`, `edit`); admins have every right and see everything, so their role
 * is `edit` in every space.
 */
import type { components } from '#lib/api/schema.ts';

type Document = Pick<components['schemas']['DocumentDetails'], 'access'>;
type Trashable = Pick<components['schemas']['DocumentDetails'], 'access' | 'trash'>;
type Filed = Trashable &
	Pick<components['schemas']['DocumentDetails'], 'media_type'> & {
		processing: Pick<components['schemas']['DocumentDetails']['processing'], 'status'>;
	};
type Paged = Filed & Pick<components['schemas']['DocumentDetails'], 'page_count'>;
type Actor = {
	id: string;
	role?: components['schemas']['Role'] | null;
	active?: boolean | null;
} | null;
type Owned = { owner_id: string | null };
type SpaceLike = Pick<components['schemas']['SpaceOut'], 'id' | 'role' | 'personal_of'>;
type UserLike = Pick<components['schemas']['UserOut'], 'id' | 'personal_space_id' | 'active'>;
type RuleLike = Pick<components['schemas']['RuleOut'], 'scope' | 'space_id'> & {
	managed_by_document_type_id?: string | null;
	/** Its steps, where known: a rule that asks runs on arrival only. */
	actions?: readonly { type: string }[];
};

const isAdmin = (user: Actor): boolean => user?.role === 'admin';
const owns = (item: Owned, user: Actor): boolean => user !== null && item.owner_id === user.id;
const edits = (spaces: readonly SpaceLike[], id: string | null): boolean =>
	spaces.some((space) => space.id === id && space.role === 'edit');

/** Change the metadata, review, retry, reprocess, delete, read the processing log and move:
 * the editors of the document's space and admins (their access is `edit`). In the trash they
 * read its log and restore it, nothing else (`canChange`). */
export function canEdit(document: Document, user: Actor): boolean {
	return user !== null && document.access === 'edit';
}

/** Change it (`canEdit`), while it is not in the trash: there it is read only. */
export function canChange(document: Trashable, user: Actor): boolean {
	return canEdit(document, user) && !document.trash;
}

/** Replace its file with a new version (`POST /documents/{id}/versions`): who changes it
 * (`canChange`), while it is not processed, unless it is a mail (415
 * `mail_file_not_replaceable`). */
export function canReplaceFile(document: Filed, user: Actor): boolean {
	return (
		canChange(document, user) &&
		document.processing.status !== 'processing' &&
		document.media_type !== 'message/rfc822'
	);
}

/** Edit its pages (`POST /documents/{id}/edit`), merging others in too: where its file takes a
 * new version (`canReplaceFile`) and its pages are there to show. */
export function canEditPages(document: Paged, user: Actor): boolean {
	return canReplaceFile(document, user) && Boolean(document.page_count);
}

/** Restore it from the trash: its editors (`canEdit`). */
export function canRestore(document: Trashable, user: Actor): boolean {
	return canEdit(document, user) && Boolean(document.trash);
}

/** Spaces the caller files into and moves into: the ones they edit (every one for admins), also
 * another user's personal space they edit, which stays theirs to move into when its user is
 * deactivated. Any personal space of another user takes documents as a hand-over
 * (`spaceOptions`). */
export function editableSpaces<T extends SpaceLike>(spaces: readonly T[]): T[] {
	return spaces.filter((space) => space.role === 'edit');
}

/** The other users a document is handed over to: into their personal space
 * (`personal_space_id` of `GET /users`), without being a member there. Deactivated users take
 * nothing. */
export function handOverTargets<T extends UserLike>(
	users: readonly T[],
	user: Actor
): (T & { personal_space_id: string })[] {
	return users.filter(
		(other): other is T & { personal_space_id: string } =>
			other.id !== user?.id && other.active !== false && !!other.personal_space_id
	);
}

/** Rename and delete a space: its editors and admins; never a personal space. */
export function canManageSpace(space: SpaceLike, user: Actor): boolean {
	return user !== null && space.personal_of === null && space.role === 'edit';
}

/** Describe a space for the language model: who chooses its members (the core's rule, 403
 * `personal_space_describe`). The editors of a shared space and admins; a personal space only
 * its user and admins, not someone who edits it along. */
export function canDescribeSpace(space: SpaceLike, user: Actor): boolean {
	return canChooseMembers(space, user);
}

/** Add, change and remove members: the editors of a space and admins; the members of a personal
 * space only its user and admins. */
export function canChooseMembers(space: SpaceLike, user: Actor): boolean {
	if (user === null) return false;
	if (space.personal_of !== null) return space.personal_of === user.id || isAdmin(user);
	return space.role === 'edit';
}

/** Leave a space: every member, a reader too; not the user of a personal space, and not the last
 * editor of a space. */
export function canLeaveSpace(
	space: SpaceLike & { members: readonly { user_id: string; role: string }[] },
	user: Actor
): boolean {
	if (user === null || space.personal_of === user.id) return false;
	const own = space.members.find((member) => member.user_id === user.id);
	if (!own) return false;
	return own.role !== 'edit' || space.members.filter((member) => member.role === 'edit').length > 1;
}

/** Change, delete, test a webhook and renew its secret: its owner and admins. */
export function canManageWebhook(webhook: Owned, user: Actor): boolean {
	return owns(webhook, user) || isAdmin(user);
}

/** Change, enable, disable and delete a rule: a space rule the editors of its space, a global
 * rule admins (admins any rule); the rule of a document type's title pattern nobody (it follows
 * the type). */
export function canChangeRule(rule: RuleLike, user: Actor, spaces: readonly SpaceLike[]): boolean {
	if (rule.managed_by_document_type_id) return false;
	if (isAdmin(user)) return true;
	return user !== null && rule.scope === 'space' && edits(spaces, rule.space_id);
}

/** Apply a rule to existing documents: a space rule the editors of its space and admins; a
 * global rule anyone (on the documents they edit). Not a rule that asks a webhook: it runs on
 * arrival only (the API refuses its dry run). */
export function canApplyRule(rule: RuleLike, user: Actor, spaces: readonly SpaceLike[]): boolean {
	if (user === null) return false;
	if (rule.actions?.some((action) => action.type === 'ask_webhook')) return false;
	return rule.scope === 'global' || isAdmin(user) || edits(spaces, rule.space_id);
}

/** Lists of every user (documents, inbox, search, rules): admins only. */
export function canListAllUsers(user: Actor): boolean {
	return isAdmin(user);
}
