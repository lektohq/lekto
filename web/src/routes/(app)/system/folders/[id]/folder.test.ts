// The page of an intake folder: its head, its log page by page with where each file went, the
// tip of its log names how many files Lekto keeps; a folder that is not there has one problem.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { FolderFile } from '#lib/folder-log.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { events } from '#lib/events.svelte.ts';
import { calls, fakeApi, noContent, notFound } from '#lib/testing/api.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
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
		events.stop();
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

	it('reads the folder and its log again when a run of it ends, not when one of another does', async () => {
		const send = streamEvents();
		const api = fakeApi({
			'GET /api/v1/intake-folders/f1': () => FOLDER,
			'GET /api/v1/intake-folders/f1/files': () => ({ items: [FILE], total: 1, next_offset: null }),
			'GET /api/v1/intake-folders/f1/files/summary': () => SUMMARY
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('table');
		const asked = () =>
			calls(api).filter((call) => call.startsWith('GET /api/v1/intake-folders/f1/files?'));
		expect(asked()).toHaveLength(1);
		send('intake_folder.scanned', { folder_id: 'f2' });
		await settled();
		expect(asked()).toHaveLength(1);
		send('intake_folder.scanned', { folder_id: 'f1' });
		await waitFor(() => expect(asked()).toHaveLength(2));
		expect(calls(api).filter((call) => call === 'GET /api/v1/intake-folders/f1')).toHaveLength(2);
	});

	it('starts a run on demand', async () => {
		const api = fakeApi({
			'GET /api/v1/intake-folders/f1': () => FOLDER,
			'GET /api/v1/intake-folders/f1/files': () => ({ items: [], total: 0, next_offset: null }),
			'GET /api/v1/intake-folders/f1/files/summary': () => ({ ...SUMMARY, waiting: [] }),
			'POST /api/v1/intake-folders/f1/scan': () => new Response(null, { status: 202 })
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		const user = userEvent.setup();
		await user.click((await screen.findAllByRole('button', { name: m.folder_scan() }))[0]);
		await waitFor(() => expect(calls(api)).toContain('POST /api/v1/intake-folders/f1/scan'));
	});

	it('goes back to the intake channels after deleting the folder in its dialog, as from its head', async () => {
		let gone = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/intake-folders/f1': () =>
					gone ? notFound('intake folder', 'f1') : folderOf({ id: 'f1', name: 'Scanner' }),
				'GET /api/v1/intake-folders/f1/files': () => ({ items: [], total: 0, next_offset: null }),
				'GET /api/v1/intake-folders/f1/files/summary': () => ({ ...SUMMARY, waiting: [] }),
				'GET /api/v1/users': () => [],
				'DELETE /api/v1/intake-folders/f1': () => {
					gone = true;
					return noContent();
				}
			})
		);
		render(Page);
		const user = userEvent.setup();
		await user.click(await screen.findByRole('button', { name: m.edit_do() }));
		const dialog = await screen.findByRole('dialog');
		await user.click(
			within(dialog).getByRole('button', { name: m.folder_delete_title({ name: 'Scanner' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/system?tab=intake'));
		// Not on the page of a folder that is gone.
		expect(screen.queryByText(m.folder_not_found())).toBeNull();
	});
});
