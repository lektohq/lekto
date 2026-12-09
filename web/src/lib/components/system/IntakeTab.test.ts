import { render, screen } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import IntakeTab from './IntakeTab.svelte';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';

const MAILBOX = mailboxOf({
	status: {
		last_attempt_at: '2026-11-05T09:00:00Z',
		last_success_at: '2026-11-05T09:00:00Z',
		mails: 3,
		documents: 4,
		skipped_at: '2026-11-05T09:00:00Z',
		skipped: { code: 'mail_too_large', params: { subject: 'Fotos', size: 180, max: 134 } }
	}
});

const FOLDER = folderOf({
	name: 'Scanner',
	status: {
		last_attempt_at: '2026-12-09T09:00:00Z',
		last_success_at: '2026-12-09T09:00:00Z',
		error: null,
		files: 2,
		documents: 2,
		file_failed_at: '2026-12-09T09:00:00Z',
		file_failed: { code: 'folder_file_unreadable', params: { file: 'scan.pdf' } }
	}
});

describe('IntakeTab', () => {
	beforeEach(() => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes': () => [MAILBOX],
				'GET /api/v1/intake-folders': () => [FOLDER]
			})
		);
	});

	it('shows the folders beside the mailboxes, with a file that could not be taken', async () => {
		render(IntakeTab);
		expect(await screen.findByText('Scanner')).toBeTruthy();
		expect(screen.getByText(m.folder_status_ok())).toBeTruthy();
		expect(screen.getByText(/scan\.pdf/)).toBeTruthy();
		expect(screen.getByRole('link', { name: m.folder_open({ name: 'Scanner' }) })).toBeTruthy();
		expect(screen.getByRole('button', { name: m.folder_new() })).toBeTruthy();
	});

	it('shows a mail left out because it was too large', async () => {
		render(IntakeTab);
		expect(await screen.findByText('Haushalt')).toBeTruthy();
		expect(screen.getByText(m.mail_status_ok())).toBeTruthy();
		expect(screen.getByText(/Fotos/)).toBeTruthy();
		expect(screen.getByText(/180/)).toBeTruthy();
	});
});
