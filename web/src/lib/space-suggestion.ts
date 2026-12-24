/**
 * The space Lekto suggests for a document (the judge's open `space` check): which one, its
 * name, who sees the document there that does not see it now, and whom the document names who
 * would not see it there (`unseen_by`); and whom it hands the document over to (`receiverOf`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { isCheckField } from '#lib/check-fields.ts';
import { formatList } from '#lib/i18n.ts';
import type { components } from '#lib/api/schema.ts';
import { describeValue } from '#lib/describe.ts';
import { holderOf, userLabel, type Lookup, type UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';

type OpenNode = components['schemas']['OpenNodeOut'];
type NodeReview = components['schemas']['NodeReviewOut'];
type Check = components['schemas']['FieldCheckOut'];

/** The open `space` checks, in the order of the nodes. */
function spaceChecks(open: readonly OpenNode[]): Check[] {
	return open.flatMap((node) => node.fields.filter((check) => isCheckField(check.field, 'space')));
}

/** The open `space` check that decides where the document goes: the first with a suggestion,
 * without any the first; null without one. */
export function openSpaceCheck(open: readonly OpenNode[]): Check | null {
	const checks = spaceChecks(open);
	return checks.find((check) => typeof check.suggestion === 'string') ?? checks[0] ?? null;
}

/** The suggested space of the open fields (`openSpaceCheck`). */
export function suggestedSpace(open: readonly OpenNode[]): string | null {
	const suggestion = openSpaceCheck(open)?.suggestion;
	return typeof suggestion === 'string' ? suggestion : null;
}

/** Whether the only open point is the suggested space (a failed node is one, without fields). */
export function onlySpace(open: readonly OpenNode[]): boolean {
	if (open.some((node) => node.outcome === 'failed')) return false;
	const fields = open.flatMap((node) => node.fields);
	return fields.length > 0 && fields.every((check) => isCheckField(check.field, 'space'));
}

/** Whether the caller can tell which space `target` is: one of theirs, or a user's personal one. */
export function knownSpace(target: string, lookup: Lookup | null): boolean {
	if (!lookup) return false;
	return (
		lookup.spaces.some((space) => space.id === target) ||
		holderOf(lookup.users, target) !== undefined
	);
}

/** For whom a waiting document is new once it is filed in `target`, by name: the active members
 * there who are none of `current`, and those who edit there and only read here, as only editors
 * see it while it waits (the API's `confirmed_into`). For another user's personal space the
 * caller is no member of, that user. The user with the id `but` is left out; where the caller
 * does not see `current`, all of `target` are named. */
export function newReaders(
	target: string,
	current: string,
	lookup: Lookup | null,
	but?: string
): string[] {
	if (!lookup) return [];
	const there = lookup.spaces.find((space) => space.id === target);
	const here = lookup.spaces.find((space) => space.id === current);
	const already = (user: string, edits: boolean) =>
		here?.members.some((member) => member.user_id === user && (member.role === 'edit' || !edits));
	if (there) {
		return there.members
			.filter((member) => member.active !== false)
			.filter((member) => !already(member.user_id, member.role === 'edit'))
			.filter((member) => member.user_id !== but)
			.map((member) => userLabel(member));
	}
	const holder = holderOf(lookup.users, target);
	if (holder && holder.id === but) return [];
	return holder && !already(holder.id, true) ? [userLabel(holder)] : [];
}

/** The user a document moved to `target` is handed over to: whose personal space it is, unless
 * that is the caller, whoever is a member of it (the API's `can_hand_over`); null for any other
 * space. A document that lies in `target` already goes nowhere: the callers ask first. */
export function receiverOf(
	target: string,
	lookup: Pick<Lookup, 'users'>,
	viewer: { id: string | undefined }
): UserName | null {
	const holder = holderOf(lookup.users, target);
	return holder && holder.id !== viewer.id ? holder : null;
}

/** The users the open `space` check (`openSpaceCheck`) lists as named in the document but not
 * seeing it where the check leads. */
export function unseenBy(open: readonly OpenNode[]): string[] {
	return openSpaceCheck(open)?.unseen_by ?? [];
}

/** Whom the document names who does not see it where it lies, from the judge's space check
 * when that settled without a person (it stays, or the judge moved it): those still no member
 * of `current`. The API names someone else only where the text has their display name. */
export function unseenHere(
	nodes: readonly NodeReview[],
	current: string,
	lookup: Lookup | null
): string[] {
	const check = nodes
		.find((node) => node.node === 'judge')
		?.fields.find((field) => isCheckField(field.field, 'space'));
	if (!check || check.outcome !== 'ok' || !check.unseen_by?.length) return [];
	const here = lookup?.spaces.find((space) => space.id === current);
	return check.unseen_by.filter((id) => !here?.members.some((member) => member.user_id === id));
}

/** "Genannt, sieht es dort aber nicht: Jane Doe": those `ids` by name; someone the caller
 * cannot tell stays unnamed. Empty without any. */
export function unseenText(ids: readonly string[], lookup: Lookup | null): string {
	if (ids.length === 0) return '';
	const names = ids.map((id) => {
		const user = lookup?.users.find((entry) => entry.id === id);
		return user ? userLabel(user) : null;
	});
	const known = names.filter((name): name is string => name !== null);
	const listed = known.length < names.length ? [...known, m.space_named_someone()] : known;
	return m.space_named_unseen({ names: formatList(listed) });
}

/** "Vorschlag: Haushalt (sichtbar für erika)": the suggested space and who sees it there anew;
 * another user's personal space as a hand-over ("Vorschlag: Übergeben an Erika"); a space the
 * caller cannot see is not named. */
export function suggestionText(
	target: string,
	current: string,
	lookup: Lookup | null,
	viewer: { id: string | undefined }
): string {
	if (!lookup || !knownSpace(target, lookup)) {
		return m.space_suggestion({ space: m.space_unseen() });
	}
	const receiver = target === current ? null : receiverOf(target, lookup, viewer);
	if (receiver) return m.space_suggestion_hand_over({ name: userLabel(receiver) });
	const space = describeValue(target, lookup);
	const names = newReaders(target, current, lookup);
	return names.length > 0
		? m.space_suggestion_for({ space, names: formatList(names) })
		: m.space_suggestion({ space });
}
