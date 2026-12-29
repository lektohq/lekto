import { waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import { PAGES } from '#lib/addresses.ts';
import { ApiError } from '#lib/api/problem.ts';
import { formatList, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { problemOf } from '#lib/testing/api.ts';
import { OWNER, trashOf } from '#lib/testing/documents.ts';
import { nodeState } from '#lib/testing/pipeline.ts';
import { heldForTrash, keptFor, leftUntil, trashedToast, trashReason, trashTwin } from './trash.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const users = [
	{ id: OWNER, username: 'erika', display_name: 'Erika Mustermann', active: true }
] as Parameters<typeof trashReason>[1];

describe('why a document lies in the trash', () => {
	it('names who deleted it, or no one once the account is gone', () => {
		expect(trashReason(trashOf(), users)).toBe(
			m.trash_reason_deleted({ name: 'Erika Mustermann' })
		);
		expect(trashReason(trashOf({ trashed_by: null }), users)).toBe(
			m.trash_reason_deleted_anonymous()
		);
	});

	it('says that a rule laid it there', () => {
		expect(trashReason(trashOf({ reason: 'rule', trashed_by: null }), users)).toBe(
			m.trash_reason_rule()
		);
	});

	it('names what it was merged or split into', () => {
		const merged = trashOf({ reason: 'merged', merged_into: { id: 'd2', title: 'Nebenkosten' } });
		expect(trashReason(merged, users)).toBe(
			m.trash_reason_merged({ title: quoted('Nebenkosten') })
		);
		const split = trashOf({
			reason: 'split',
			split_into: [
				{ id: 'a', title: 'A' },
				{ id: 'b', title: 'B' }
			]
		});
		expect(trashReason(split, users)).toBe(
			m.trash_reason_split({ count: '2', titles: formatList([quoted('A'), quoted('B')]) })
		);
		const one = trashOf({ reason: 'split', split_into: [{ id: 'a', title: 'A' }] });
		expect(trashReason(one, users)).toBe(m.trash_reason_split_one({ titles: quoted('A') }));
	});

	it('says it was merged or split without naming what the person may not read', () => {
		expect(trashReason(trashOf({ reason: 'merged' }), users)).toBe(m.trash_reason_merged_unseen());
		expect(trashReason(trashOf({ reason: 'split' }), users)).toBe(m.trash_reason_split_unseen());
	});
});

describe('how long the trash keeps it', () => {
	it('counts days, and hours at nought days', () => {
		expect(keptFor(trashOf())).toBe(m.trash_kept_days({ count: '30' }));
		expect(keptFor(trashOf({ purge_at: '2026-12-10T10:00:00Z' }))).toBe(m.trash_kept_days_one());
		expect(keptFor(trashOf({ purge_at: '2026-12-09T12:00:00Z' }))).toBe(
			m.trash_kept_hours({ count: '2' })
		);
		// Less than half an hour is an hour still, not none.
		expect(keptFor(trashOf({ purge_at: '2026-12-09T10:10:00Z' }))).toBe(m.trash_kept_hours_one());
	});

	it('says how long is left, and "shortly" in the last hour or when due', () => {
		const now = Date.parse('2026-12-09T10:00:00Z');
		expect(leftUntil('2027-01-08T10:00:00Z', now)).toBe(m.trash_left_days({ count: '30' }));
		// Deleted a minute ago, it is the period still.
		expect(leftUntil('2027-01-08T09:59:00Z', now)).toBe(m.trash_left_days({ count: '30' }));
		expect(leftUntil('2026-12-10T12:00:00Z', now)).toBe(m.trash_left_days_one());
		// A whole day left is a day, not 24 hours, also a minute later.
		expect(leftUntil('2026-12-10T10:00:00Z', now)).toBe(m.trash_left_days_one());
		expect(leftUntil('2026-12-10T09:59:00Z', now)).toBe(m.trash_left_days_one());
		expect(leftUntil('2026-12-09T15:20:00Z', now)).toBe(m.trash_left_hours({ count: '5' }));
		expect(leftUntil('2026-12-09T11:10:00Z', now)).toBe(m.trash_left_hours_one());
		expect(leftUntil('2026-12-09T10:20:00Z', now)).toBe(m.trash_left_soon());
		expect(leftUntil('2026-12-09T09:00:00Z', now)).toBe(m.trash_left_soon());
	});
});

describe('a file that lies in the trash and came in again', () => {
	it('names the old one, null where the caller does not read it', () => {
		expect(trashTwin([{ code: 'file_in_trash', params: { id: 'old' } }])).toBe('old');
		expect(trashTwin([{ code: 'file_in_trash_unseen', params: {} }])).toBeNull();
		expect(trashTwin([{ code: 'duplicate_of', params: { id: 'old' } }])).toBeUndefined();
		expect(trashTwin(undefined)).toBeUndefined();
	});

	it('is held while its receiving failed', () => {
		const node = (outcome: 'ok' | 'failed') => nodeState('receive', outcome);
		expect(heldForTrash({ nodes: [node('failed')] })).toBe(true);
		expect(heldForTrash({ nodes: [node('ok')] })).toBe(false);
	});
});

describe('the word that something went to the trash', () => {
	it('leads there', () => {
		const said = vi.spyOn(toast, 'success').mockReturnValue('');
		trashedToast({ title: 'Mietvertrag' });
		const { cancel } = said.mock.calls[0][1] as { cancel: { label: string; onClick(): void } };
		expect(cancel.label).toBe(m.trash_title());
		cancel.onClick();
		expect(goto).toHaveBeenCalledExactlyOnceWith(PAGES.trash);
	});

	it('says why the way back out of it fails', async () => {
		const said = vi.spyOn(toast, 'success').mockReturnValue('');
		const failed = vi.spyOn(toast, 'error').mockReturnValue('');
		const undo = () =>
			Promise.reject(new ApiError(409, problemOf(409, { detail: 'already gone' }), null));
		trashedToast({ title: 'Mietvertrag', undo });
		const { action } = said.mock.lastCall![1] as { action: { onClick(event?: MouseEvent): void } };
		action.onClick();
		await waitFor(() => expect(failed).toHaveBeenCalledOnce());
		expect(failed.mock.calls[0][0]).toContain('already gone');
	});
});
