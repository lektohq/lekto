import { describe, expect, it } from 'vitest';
import { quoted } from '#lib/i18n.ts';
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
	it('notes the reason of a file whatever became of it', () => {
		const reason = { code: 'mail_attachments_left', params: { count: 3, max: 100 } } as const;
		const said = m.reason_mail_attachments_left({ count: '3', max: '100' });
		for (const outcome of ['taken', 'no_rule', 'known', 'failed'] as const) {
			expect(noteOf(file({ outcome, reason })), outcome).toBe(said);
		}
	});

	it('names the document a known file is, where the reader sees it', () => {
		const known = { outcome: 'known', rule: null, rule_id: null } as const;
		const document = { id: 'd1', title: 'Abschlag Dezember' };
		expect(takenText(file({ ...known, document }))).toBe(
			m.folder_known_as({ title: quoted('Abschlag Dezember') })
		);
		expect(takenText(file({ ...known, document_hidden: true }))).toBe('');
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
