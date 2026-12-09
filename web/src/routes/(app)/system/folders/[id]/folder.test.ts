// The page of an intake folder: its head, its log page by page with where each file went, the
// tip of its log names how many files Lekto keeps; a folder that is not there has one problem.
import { render, screen, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { FolderFile } from '#lib/folder-log.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, notFound } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf } from '#lib/testing/system.ts';
import Page from './+page.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const FOLDER = folderOf({
	name: 'Scanner',
	status: { last_success_at: '2026-12-09T09:00:00Z', files: 1, documents: 1 }
});

const FILE: FolderFile = {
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
	document: { id: 'doc-1', title: 'Stadtwerke – Dezember' },
	document_hidden: false,
	after: 'moved',
	moved_to: 'done/post/scan.pdf',
	gone_at: null,
	waiting: false,
	leaving: false,
	next_rule: null
};

const SUMMARY = {
	counts: { taken: 1 },
	rules: [{ id: 'p1', name: 'Post', enabled: true }],
	waiting: [{ rule: { id: 'p1', name: 'Post', enabled: true }, files: 2 }],
	kept: 500
};

describe('the page of an intake folder', () => {
	beforeEach(() => {
		signIn('admin');
		goTo('/ui/system/folders/f1', { id: 'f1' });
	});

	afterEach(() => {
		session.clear();
		localStorage.clear();
	});

	it('shows the files it read, where each went, and which rules take the waiting ones', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/intake-folders/f1': () => FOLDER,
				'GET /api/v1/intake-folders/f1/files': () => ({
					items: [FILE],
					total: 1,
					next_offset: null
				}),
				'GET /api/v1/intake-folders/f1/files/summary': () => SUMMARY
			})
		);
		render(Page);
		const table = await screen.findByRole('table');
		expect(within(table).getByText('scan.pdf')).toBeTruthy();
		expect(within(table).getByText('post/')).toBeTruthy();
		expect(
			within(table).getByText(m.folder_went_moved({ target: 'done/post/scan.pdf' }))
		).toBeTruthy();
		expect(
			within(table).getByRole('button', { name: m.folder_document_open({ name: 'scan.pdf' }) })
		).toBeTruthy();
		expect(screen.getByText(m.folder_status_ok())).toBeTruthy();
		expect(
			screen.getByText(
				m.folder_waiting_note({
					count: '2',
					rules: m.mailbox_waiting_rule({ name: 'Post', count: '2' })
				})
			)
		).toBeTruthy();
		expect(screen.getAllByRole('button', { name: m.folder_scan() }).length).toBe(2);
	});

	it('says once that a folder is not there', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/intake-folders/f1': () => notFound('intake folder', 'f1') })
		);
		render(Page);
		expect(await screen.findByText(m.folder_not_found())).toBeTruthy();
		expect(screen.queryByRole('table')).toBeNull();
	});
});
