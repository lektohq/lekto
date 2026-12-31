import { describe, expect, it } from 'vitest';
import { formatMoment } from '#lib/i18n.ts';
import { NOTHING } from '#lib/intake-channels.ts';
import { m } from '#lib/paraglide/messages.js';
import { folderOf } from '#lib/testing/system.ts';
import {
	afterText,
	cautions,
	checkBody,
	checkFine,
	checkText,
	complete,
	createBody,
	DEFAULT_MOVE_TO,
	formOf,
	statusOf,
	summaryOf,
	targetLabel,
	type PathCheck
} from './intake-folders.ts';

const check = (given: Partial<PathCheck>): PathCheck => ({
	role: 'folder',
	path: '/inbox',
	exists: true,
	readable: true,
	writable: true,
	files: 3,
	folders: 1,
	...given
});

describe('an intake folder in words', () => {
	it('names a relative target with its slash, an absolute one as it is', () => {
		expect(targetLabel('done')).toBe('done/');
		expect(targetLabel('/archive')).toBe('/archive');
		expect(afterText({ after: 'move', move_to: 'done' })).toBe(
			m.folder_after_move({ target: 'done/' })
		);
		expect(afterText({ after: 'delete', move_to: 'done' })).toBe(m.folder_after_delete());
	});

	it('tells the state of its runs in its own words', () => {
		expect(statusOf(folderOf())).toEqual({ tone: 'muted', label: m.folder_status_never() });
		const fine = folderOf({ status: { last_success_at: '2026-12-09T09:00:00Z' } });
		expect(statusOf(fine)).toEqual({ tone: 'green', label: m.folder_status_ok() });
	});

	it('says its path, subfolders, interval, the last run, counts and what follows', () => {
		const folder = folderOf({
			status: { last_success_at: '2026-12-09T09:00:00Z', files: 4, documents: 4 }
		});
		expect(summaryOf(folder)).toBe(
			[
				'/inbox',
				m.folder_recursive(),
				m.mail_interval_minute(),
				m.mail_last_success({ when: formatMoment('2026-12-09T09:00:00Z') }),
				m.folder_counts({ files: '4', documents: '4' }),
				m.folder_after_delete()
			].join(' · ')
		);
		// Nothing read yet: no last run, no counts.
		expect(summaryOf(folderOf())).toBe(
			['/inbox', m.folder_recursive(), m.mail_interval_minute(), m.folder_after_delete()].join(
				' · '
			)
		);
	});

	it('names the latest file it could not take as a caution', () => {
		expect(cautions(folderOf())).toEqual([]);
		const failed = folderOf({
			status: {
				file_failed_at: '2026-12-09T09:00:00Z',
				file_failed: { code: 'folder_file_unreadable', params: { file: 'scan.pdf' } }
			}
		});
		expect(cautions(failed)[0].text).toContain('scan.pdf');
	});

	it('says why Lekto took the fallback away, before the file', () => {
		const dropped = folderOf({
			fallback_reason: { code: 'folder_fallback_person_gone', params: { user: 'anna' } },
			status: {
				file_failed_at: '2026-12-09T09:00:00Z',
				file_failed: { code: 'folder_file_unreadable', params: { file: 'scan.pdf' } }
			}
		});
		expect(cautions(dropped).map((item) => item.key)).toEqual(['fallback', 'file']);
		expect(cautions(dropped)[0].text).toBe(m.reason_folder_fallback_person_gone({ user: 'anna' }));
	});

	it('words what its check found at each path', () => {
		expect(checkText(check({}))).toBe(
			`${m.folder_check_read_write()}, ${m.folder_check_files({ count: '3' })}, ${m.folder_check_folders_one()}`
		);
		expect(checkText(check({ files: 1, folders: 0 }))).toBe(
			`${m.folder_check_read_write()}, ${m.folder_check_files_one()}, ${m.folder_check_folders({ count: '0' })}`
		);
		expect(checkText(check({ exists: false }))).toBe(m.folder_check_missing());
		expect(checkText(check({ role: 'move_to', exists: false }))).toBe(m.folder_check_made_later());
		expect(checkText(check({ readable: false }))).toBe(m.folder_check_unreadable());
		// What Lekto may only read, the intake folder too, is said so.
		expect(checkText(check({ writable: false }))).toContain(m.folder_check_read_only());
		expect(checkFine(check({}))).toBe(true);
		expect(checkFine(check({ writable: false }))).toBe(false);
		expect(checkFine(check({ readable: false }))).toBe(false);
		expect(checkFine(check({ role: 'failed_to', exists: false }))).toBe(true);
		expect(checkFine(check({ exists: false }))).toBe(false);
	});
});

describe('the dialog of an intake folder', () => {
	it('starts with subfolders, every minute, nothing without a rule, deleting taken files', () => {
		const form = formOf(null);
		expect([form.recursive, form.interval, form.fallback, form.after]).toEqual([
			true,
			'1',
			NOTHING,
			'delete'
		]);
		expect(complete(form)).toBe(false);
		expect(complete({ ...form, name: 'Scanner', path: 'inbox' })).toBe(false);
		expect(complete({ ...form, name: 'Scanner', path: '/inbox' })).toBe(true);
	});

	it('needs the target it moves taken files to, and always the one for failed files', () => {
		const form = { ...formOf(null), name: 'Scanner', path: '/inbox', moveTo: ' ' };
		expect(complete({ ...form, after: 'move' })).toBe(false);
		expect(complete({ ...form, after: 'delete' })).toBe(true);
		expect(complete({ ...form, failedTo: ' ' })).toBe(false);
		// The API wants a target all the same: the one a new folder starts with.
		expect(createBody(form).move_to).toBe(DEFAULT_MOVE_TO);
	});

	it('sends what it holds, the person of the fallback as the API takes it', () => {
		const form = { ...formOf(null), name: ' Scanner ', path: '/inbox ', fallback: 'u1' };
		expect(createBody(form)).toEqual({
			name: 'Scanner',
			path: '/inbox',
			recursive: true,
			interval_minutes: 1,
			fallback: 'everything',
			fallback_user_id: 'u1',
			after: 'delete',
			move_to: 'done',
			failed_to: 'failed'
		});
		expect(checkBody(form, 'f1')).toEqual({
			path: '/inbox',
			after: 'delete',
			move_to: 'done',
			failed_to: 'failed',
			folder_id: 'f1'
		});
	});
});
