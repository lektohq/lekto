import { describe, expect, it } from 'vitest';
import { formatList, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { heldForTrash, keptFor, leftUntil, trashReason, trashTwin, type Trash } from './trash.ts';

const trash = (more: Partial<Trash> = {}): Trash => ({
	trashed_at: '2026-12-09T10:00:00Z',
	trashed_by: 'u1',
	reason: 'deleted',
	merged_into: null,
	split_into: [],
	purge_at: '2027-01-08T10:00:00Z',
	...more
});
const users = [
	{ id: 'u1', username: 'erika', display_name: 'Erika Mustermann', active: true }
] as Parameters<typeof trashReason>[1];

describe('why a document lies in the trash', () => {
	it('names who deleted it, or no one once the account is gone', () => {
		expect(trashReason(trash(), users)).toBe(m.trash_reason_deleted({ name: 'Erika Mustermann' }));
		expect(trashReason(trash({ trashed_by: null }), users)).toBe(
			m.trash_reason_deleted_anonymous()
		);
	});

	it('says that a rule laid it there', () => {
		expect(trashReason(trash({ reason: 'rule', trashed_by: null }), users)).toBe(
			m.trash_reason_rule()
		);
	});

	it('names what it was merged or split into', () => {
		const merged = trash({ reason: 'merged', merged_into: { id: 'd2', title: 'Nebenkosten' } });
		expect(trashReason(merged, users)).toBe(
			m.trash_reason_merged({ title: quoted('Nebenkosten') })
		);
		const split = trash({
			reason: 'split',
			split_into: [
				{ id: 'a', title: 'A' },
				{ id: 'b', title: 'B' }
			]
		});
		expect(trashReason(split, users)).toBe(
			m.trash_reason_split({ count: '2', titles: formatList([quoted('A'), quoted('B')]) })
		);
		const one = trash({ reason: 'split', split_into: [{ id: 'a', title: 'A' }] });
		expect(trashReason(one, users)).toBe(m.trash_reason_split_one({ titles: quoted('A') }));
	});

	it('says it was merged or split without naming what the person may not read', () => {
		expect(trashReason(trash({ reason: 'merged' }), users)).toBe(m.trash_reason_merged_unseen());
		expect(trashReason(trash({ reason: 'split' }), users)).toBe(m.trash_reason_split_unseen());
	});
});

describe('how long the trash keeps it', () => {
	it('counts days, and hours at nought days', () => {
		expect(keptFor(trash())).toBe(m.trash_kept_days({ count: '30' }));
		expect(keptFor(trash({ purge_at: '2026-12-10T10:00:00Z' }))).toBe(m.trash_kept_days_one());
		expect(keptFor(trash({ purge_at: '2026-12-09T12:00:00Z' }))).toBe(
			m.trash_kept_hours({ count: '2' })
		);
	});

	it('says how long is left, and "shortly" in the last hour or when due', () => {
		const now = Date.parse('2026-12-09T10:00:00Z');
		expect(leftUntil('2027-01-08T10:00:00Z', now)).toBe(m.trash_left_days({ count: '30' }));
		expect(leftUntil('2026-12-10T12:00:00Z', now)).toBe(m.trash_left_days_one());
		expect(leftUntil('2026-12-09T15:30:00Z', now)).toBe(m.trash_left_hours({ count: '5' }));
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
		const node = (outcome: 'ok' | 'failed') => ({
			node: 'receive' as const,
			status: 'done' as const,
			outcome,
			started_at: null,
			finished_at: null
		});
		expect(heldForTrash({ nodes: [node('failed')] })).toBe(true);
		expect(heldForTrash({ nodes: [node('ok')] })).toBe(false);
	});
});
