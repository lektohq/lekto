/**
 * Merging documents (web/DESIGN.md, "Page stack"; `POST /documents/{id}/edit` with
 * `documents`): which documents can be merged, and why one cannot. The API checks the same:
 * the caller edits every one, none is processed or a mail, and its pages are there to show.
 */
import { formatNumber } from '#lib/i18n.ts';
import type { components } from '#lib/api/schema.ts';
import { MAIL_TYPE } from '#lib/intake.ts';
import { m } from '#lib/paraglide/messages.js';
import { canChange, canEditPages } from '#lib/permissions.ts';

type Listed = components['schemas']['ListedDocument'];
type Actor = Parameters<typeof canEditPages>[1];

/** What the stack needs of a document to take its pages. */
export type Mergeable = Pick<Listed, 'id' | 'title' | 'page_count' | 'sha256'>;

/** What tells whether a document can be merged. */
export type Candidate = Mergeable &
	Pick<
		Listed,
		'media_type' | 'access' | 'trash' | 'processing' | 'original_filename' | 'created_at'
	>;

/** The most other documents one merge takes (the API's `MAX_MERGED`). */
export const MAX_MERGED = 20;

/** Why `document` cannot join the stack now, or null: on it already (`there`), or its pages
 * not to be edited by `user` (`canEditPages`): a mail, being processed, not to be changed by
 * them, or without its page images. */
export function mergeBlock(
	document: Candidate,
	user: Actor,
	there: readonly string[] = []
): string | null {
	if (there.includes(document.id)) return m.pick_blocked_in();
	if (canEditPages(document, user)) return null;
	if (document.media_type === MAIL_TYPE) return m.pick_blocked_mail();
	if (document.processing.status === 'processing') return m.pick_blocked_processing();
	if (!canChange(document, user)) return m.pick_blocked_rights();
	return m.pick_blocked_pages();
}

/** Why the chosen documents (in their order, those the page knows) cannot be merged by `user`,
 * or null. `count`: how many are chosen; `all`: every hit is, not single ones. */
export function mergeBlocked(
	chosen: readonly Candidate[],
	count: number,
	all: boolean,
	user: Actor
): string | null {
	if (all) return m.bulk_merge_single();
	if (count < 2) return m.bulk_merge_two();
	if (count > MAX_MERGED + 1) return m.bulk_merge_many({ count: formatNumber(MAX_MERGED + 1) });
	for (const document of chosen) {
		const reason = mergeBlock(document, user);
		if (reason) return m.bulk_merge_blocked({ title: document.title, reason });
	}
	return null;
}
