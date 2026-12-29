/**
 * The trash (docs/use/trash.md): a deleted document lies there, read only, until its time is
 * up (`LEKTO_TRASH_DAYS`); the editors of its space restore it, admins delete it for good
 * before. Here what the views say of it, and the toast after deleting with its way back.
 *
 * Why it is built so: `.knowledge/plans/trash.md`.
 */
import { goto } from '$app/navigation';
import { toast } from 'svelte-sonner';
import { PAGES } from '#lib/addresses.ts';
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import type { components } from '#lib/api/schema.ts';
import { DAY_MS, daysBetween } from '#lib/dates.ts';
import { reportError } from '#lib/errors.ts';
import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
import { userName, type UserName } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';

export type Trash = components['schemas']['TrashOut'];
type Document = components['schemas']['DocumentDetails'];

const HOUR = 3_600_000;

// The documents being deleted for good from here: the event of it may come before the answer.
const deleting = new Set<string>();

/** Whether `id` is being deleted for good from here: its event is no news then. */
export const isDeletingForGood = (id: string): boolean => deleting.has(id);

async function deleteForGood<T>(id: string, send: () => Promise<T>): Promise<T> {
	deleting.add(id);
	try {
		return await send();
	} finally {
		deleting.delete(id);
	}
}

/** Delete a document in the trash for good, before its time (admins). */
export async function purgeDocument(id: string): Promise<void> {
	await deleteForGood(id, () =>
		unwrap(api.DELETE('/api/v1/documents/trash/{id}', { params: { path: { id } } }))
	);
}

/** Delete the upload of a file that lies in the trash, held red, for good: past the trash. */
export async function discardDocument(id: string): Promise<void> {
	await deleteForGood(id, () =>
		unwrap(api.POST('/api/v1/documents/{id}/discard', { params: { path: { id } } }))
	);
}

/** Restore a document from the trash; `replacing`: the upload of its file held red, which it
 * takes the place of and which is deleted for good. */
export async function restoreDocument(id: string, replacing?: string): Promise<Document> {
	const restore = () =>
		unwrap(
			api.POST('/api/v1/documents/{id}/restore', {
				params: { path: { id }, query: replacing ? { replacing } : {} }
			})
		);
	return replacing ? deleteForGood(replacing, restore) : restore();
}

/** Why a document lies in the trash: "Gelöscht von Erika Mustermann", "Zusammengeführt in
 * „Nebenkosten 2025“", "Geteilt in 2 Dokumente „A“ und „B“", "Von einer Regel"; the API names
 * only the documents the person may read. */
export function trashReason(trash: Trash, users: readonly UserName[]): string {
	if (trash.reason === 'merged')
		return trash.merged_into
			? m.trash_reason_merged({ title: quoted(trash.merged_into.title) })
			: m.trash_reason_merged_unseen();
	if (trash.reason === 'split') {
		if (trash.split_into.length === 0) return m.trash_reason_split_unseen();
		const titles = formatList(trash.split_into.map((part) => quoted(part.title)));
		return trash.split_into.length === 1
			? m.trash_reason_split_one({ titles })
			: m.trash_reason_split({ count: formatNumber(trash.split_into.length), titles });
	}
	if (trash.reason === 'rule') return m.trash_reason_rule();
	return trash.trashed_by
		? m.trash_reason_deleted({ name: userName(users, trash.trashed_by) })
		: m.trash_reason_deleted_anonymous();
}

/** How long the trash keeps a document, as one of them shows it: "30 Tage", "2 Stunden" (at
 * `LEKTO_TRASH_DAYS=0`). */
export function keptFor(trash: Trash): string {
	const span = Date.parse(trash.purge_at) - Date.parse(trash.trashed_at);
	if (span >= DAY_MS) {
		const days = daysBetween(0, span);
		return days === 1 ? m.trash_kept_days_one() : m.trash_kept_days({ count: formatNumber(days) });
	}
	const hours = Math.max(1, Math.round(span / HOUR));
	return hours === 1
		? m.trash_kept_hours_one()
		: m.trash_kept_hours({ count: formatNumber(hours) });
}

/** How long until Lekto deletes it for good, from `now`: "in 30 Tagen", "in 5 Stunden", "in
 * Kürze" (within the hour, or due: the next cleanup takes it). To the nearest, as the period is
 * (`keptFor`): right after deleting both say the same. */
export function leftUntil(purgeAt: string, now: number = Date.now()): string {
	const left = Date.parse(purgeAt) - now;
	if (left < HOUR) return m.trash_left_soon();
	const hours = Math.round(left / HOUR);
	if (hours * HOUR < DAY_MS)
		return hours === 1
			? m.trash_left_hours_one()
			: m.trash_left_hours({ count: formatNumber(hours) });
	const days = daysBetween(now, now + left);
	return days === 1 ? m.trash_left_days_one() : m.trash_left_days({ count: formatNumber(days) });
}

/** What lies in the trash after deleting: one by its title, else how many. */
function trashedText(title: string | null, count: number): string {
	if (title !== null) return m.trash_toast_one({ title: quoted(title) });
	return count === 1
		? m.trash_toast_count_one()
		: m.trash_toast_count({ count: formatNumber(count) });
}

/** After deleting: where it lies now, with the way there ("Papierkorb", on the left) and back
 * ("Rückgängig", on the right; only where the deleted ones are known by id). `undo` restores
 * them and says so; a failure is reported. `description` says more (documents that did not go
 * there). */
export function trashedToast({
	title = null,
	count = 1,
	description,
	undo = null
}: {
	title?: string | null;
	count?: number;
	description?: string;
	undo?: (() => Promise<void>) | null;
}): void {
	toast.success(trashedText(title, count), {
		...(description && { description }),
		cancel: { label: m.trash_title(), onClick: () => void goto(PAGES.trash) },
		...(undo && {
			action: {
				label: m.trash_undo(),
				onClick: () => {
					undo().catch(reportError);
				}
			}
		})
	});
}

/** Restore one document deleted just now, and say so. */
export async function undoTrash(id: string, title: string): Promise<void> {
	await restoreDocument(id);
	toast.success(m.trash_restored_one({ title: quoted(title) }));
}

/** Put a document into the trash without asking: the toast takes it back ("Rückgängig"), then
 * `onrestored`. */
export async function trashDocument(
	{ id, title }: Pick<Document, 'id' | 'title'>,
	onrestored?: () => void
): Promise<void> {
	await unwrap(api.DELETE('/api/v1/documents/{id}', { params: { path: { id } } }));
	trashedToast({ title, undo: () => undoTrash(id, title).then(onrestored) });
}

type Reason = Pick<components['schemas']['ReasonOut'], 'code' | 'params'>;

/** A document held red because its file lies in the trash (its receiving failed with
 * `file_in_trash`): the id of the one there, null where the caller does not read it
 * (`file_in_trash_unseen`); undefined for any other reasons. */
export function trashTwin(reasons: readonly Reason[] | undefined): string | null | undefined {
	for (const reason of reasons ?? []) {
		if (reason.code === 'file_in_trash_unseen') return null;
		if (reason.code === 'file_in_trash') {
			const id = reason.params.id;
			return typeof id === 'string' ? id : null;
		}
	}
	return undefined;
}

/** Held red for a file in the trash: its receiving failed, which nothing else fails. It is not
 * repeated; a person takes it in or discards it. */
export function heldForTrash(processing: Pick<Document['processing'], 'nodes'>): boolean {
	return processing.nodes.some((node) => node.node === 'receive' && node.outcome === 'failed');
}
