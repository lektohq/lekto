/**
 * The intake folders Lekto reads files from (System › Eingangskanäle › Ordner): how a folder's
 * state reads, its settings in words, what its paths' check found, and the form of its dialog
 * as the API takes it. What it shares with a mailbox comes from `#lib/intake-channels.ts`.
 */
import type { components } from '#lib/api/schema.ts';
import { formatMoment, formatNumber } from '#lib/i18n.ts';
import {
	fallbackBody,
	fallbackChoice,
	intervalLabel,
	toneOf,
	type StatusTone
} from '#lib/intake-channels.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText } from '#lib/reasons.ts';

export type IntakeFolder = components['schemas']['IntakeFolderOut'];
export type IntakeFolderCreate = components['schemas']['IntakeFolderCreate'];
export type IntakeFolderPatch = components['schemas']['IntakeFolderPatch'];
export type AfterTaking = components['schemas']['AfterTaking'];
export type PathCheck = components['schemas']['PathCheckOut'];

/** Characters at most, as the API takes them. */
export const LIMITS = { name: 100, path: 1000 } as const;

/** The targets a new folder starts with, relative to it. */
export const DEFAULT_MOVE_TO = 'done';
export const DEFAULT_FAILED_TO = 'failed';

/** A target as a person reads it: relative to the folder with a slash at the end ("done/"),
 * an absolute one as it is. */
export function targetLabel(to: string): string {
	return to.startsWith('/') ? to : `${to}/`;
}

const STATUS_LABELS: Record<StatusTone, () => string> = {
	red: m.folder_status_failing,
	green: m.folder_status_ok,
	muted: m.folder_status_never
};

/** The state of a folder's runs as its badge shows it. */
export function statusOf(folder: IntakeFolder): { tone: StatusTone; label: string } {
	const tone = toneOf(folder.status);
	return { tone, label: STATUS_LABELS[tone]() };
}

/** What becomes of a taken file, in words: "danach löschen", "danach nach done/". */
export function afterText(folder: Pick<IntakeFolder, 'after' | 'move_to'>): string {
	return folder.after === 'move'
		? m.folder_after_move({ target: targetLabel(folder.move_to) })
		: m.folder_after_delete();
}

/** The line under a folder's name: path, subfolders, interval, the last run, counts, after. */
export function summaryOf(folder: IntakeFolder): string {
	const parts = [
		folder.path,
		folder.recursive ? m.folder_recursive() : m.folder_not_recursive(),
		intervalLabel(folder.interval_minutes)
	];
	const { last_attempt_at: tried, last_success_at: worked, files, documents } = folder.status;
	if (worked) parts.push(m.mail_last_success({ when: formatMoment(worked) }));
	else if (tried) parts.push(m.mail_last_attempt({ when: formatMoment(tried) }));
	if (files > 0)
		parts.push(m.folder_counts({ files: formatNumber(files), documents: formatNumber(documents) }));
	parts.push(afterText(folder));
	return parts.join(' · ');
}

/** Why Lekto set the folder's fallback to nothing, and the latest file it could not take,
 * delete or move, as lines in the lane's yellow (web/DESIGN.md, "Intake channels"). */
export function cautions(folder: IntakeFolder): { key: string; text: string }[] {
	const found: { key: string; text: string }[] = [];
	if (folder.fallback_reason) {
		found.push({ key: 'fallback', text: reasonText(folder.fallback_reason) });
	}
	const { file_failed: failed, file_failed_at: when } = folder.status;
	if (failed && when) {
		found.push({
			key: 'file',
			text: m.folder_file_failed({ when: formatMoment(when), reason: reasonText(failed) })
		});
	}
	return found;
}

/** What the check found at a path, in words: what Lekto may do there, what lies in it. */
export function checkText(check: PathCheck): string {
	if (!check.exists) {
		return check.role === 'folder' ? m.folder_check_missing() : m.folder_check_made_later();
	}
	if (!check.readable) return m.folder_check_unreadable();
	const parts = [check.writable ? m.folder_check_read_write() : m.folder_check_read_only()];
	if (check.role === 'folder') {
		parts.push(
			m.folder_check_contents({
				files: formatNumber(check.files),
				folders: formatNumber(check.folders)
			})
		);
	}
	return parts.join(', ');
}

/** Whether the check found the path as the folder needs it: the folder readable and writable,
 * a target writable or yet to be made. */
export function checkFine(check: PathCheck): boolean {
	if (!check.exists) return check.role !== 'folder';
	return check.readable && check.writable;
}

/** What the dialog of a folder holds. */
export interface FolderForm {
	name: string;
	path: string;
	recursive: boolean;
	interval: string;
	/** `NOTHING` or the id of the person everything is taken for. */
	fallback: string;
	after: AfterTaking;
	moveTo: string;
	failedTo: string;
}

export function formOf(folder: IntakeFolder | null): FolderForm {
	if (!folder) {
		return {
			name: '',
			path: '',
			recursive: true,
			interval: '1',
			fallback: fallbackChoice(null),
			after: 'delete',
			moveTo: DEFAULT_MOVE_TO,
			failedTo: DEFAULT_FAILED_TO
		};
	}
	return {
		name: folder.name,
		path: folder.path,
		recursive: folder.recursive,
		interval: String(folder.interval_minutes),
		fallback: fallbackChoice(folder),
		after: folder.after,
		moveTo: folder.move_to,
		failedTo: folder.failed_to
	};
}

/** Whether the form can be saved: everything it needs is there. */
export function complete(form: FolderForm): boolean {
	return (
		form.name.trim() !== '' &&
		form.path.trim().startsWith('/') &&
		(form.after !== 'move' || form.moveTo.trim() !== '') &&
		form.failedTo.trim() !== ''
	);
}

function settings(form: FolderForm) {
	return {
		recursive: form.recursive,
		interval_minutes: Number(form.interval),
		...fallbackBody(form.fallback),
		after: form.after,
		move_to: form.moveTo.trim() || DEFAULT_MOVE_TO,
		failed_to: form.failedTo.trim()
	};
}

export function createBody(form: FolderForm): IntakeFolderCreate {
	return { name: form.name.trim(), path: form.path.trim(), ...settings(form) };
}

export function patchBody(form: FolderForm): IntakeFolderPatch {
	return createBody(form);
}

/** The paths of the form as the check takes them (`POST /intake-folders/check`). */
export function checkBody(form: FolderForm, folderId: string | null) {
	return {
		path: form.path.trim(),
		after: form.after,
		move_to: form.moveTo.trim() || undefined,
		failed_to: form.failedTo.trim() || undefined,
		...(folderId ? { folder_id: folderId } : {})
	};
}
