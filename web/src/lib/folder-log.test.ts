import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import {
	noteOf,
	takenText,
	viewCount,
	waitingText,
	wentText,
	type FolderFile,
	type FolderSummary
} from './folder-log.ts';

const file = (given: Partial<FolderFile>): FolderFile => ({
	id: 'r1',
	path: 'post/scan.pdf',
	subfolder: 'post',
	filename: 'scan.pdf',
	size: 1200,
	modified_at: '2026-12-09T08:59:00Z',
	file_type: 'pdf',
	outcome: 'taken',
	reason: null,
	rule: 'Post',
	rule_id: 'p1',
	read_at: '2026-12-09T09:00:00Z',
	decided_at: '2026-12-09T09:00:00Z',
	later: false,
	document: null,
	document_hidden: false,
	after: 'deleted',
	moved_to: null,
	gone_at: null,
	waiting: false,
	leaving: false,
	next_rule: null,
	...given
});

describe('the log of an intake folder', () => {
	it('says who took a file, the folder for its fallback', () => {
		expect(takenText(file({}))).toBe(m.mailbox_by_rule({ name: 'Post' }));
		expect(takenText(file({ rule: null, rule_id: null }))).toBe(m.folder_by_fallback());
		expect(takenText(file({ outcome: 'no_rule' }))).toBe('');
	});

	it('notes the rule that takes a waiting file, a file gone, a reason', () => {
		const next = { id: 'p2', name: 'Rechnungen', enabled: true };
		expect(noteOf(file({ outcome: 'no_rule', next_rule: next }))).toBe(
			m.folder_next_rule({ name: 'Rechnungen' })
		);
		expect(noteOf(file({ outcome: 'no_rule', gone_at: '2026-12-09T10:00:00Z' }))).toBe(
			m.folder_gone()
		);
	});

	it('says where the file went', () => {
		expect(wentText(file({}))).toBe(m.folder_went_deleted());
		expect(wentText(file({ after: 'moved', moved_to: 'done/post/scan.pdf' }))).toBe(
			m.folder_went_moved({ target: 'done/post/scan.pdf' })
		);
		expect(wentText(file({ after: null }))).toBe(m.folder_went_there());
		expect(wentText(file({ after: null, gone_at: '2026-12-09T10:00:00Z' }))).toBe(
			m.folder_went_gone()
		);
	});

	it('counts its views and says which rules take the waiting files', () => {
		const summary: FolderSummary = {
			counts: { taken: 3, no_rule: 2, failed: 1 },
			rules: [],
			waiting: [{ rule: { id: 'p1', name: 'Post', enabled: true }, files: 2 }],
			kept: 500
		};
		expect([viewCount(summary, 'all'), viewCount(summary, 'no_rule')]).toEqual([6, 2]);
		expect(waitingText(summary)).toBe(
			m.folder_waiting_note({
				count: '2',
				rules: m.mailbox_waiting_rule({ name: 'Post', count: '2' })
			})
		);
	});
});
