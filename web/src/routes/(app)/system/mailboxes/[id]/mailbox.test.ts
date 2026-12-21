// The page of a mailbox: the mails it fetched, a page of them. The frame it shares with the page
// of an intake folder (tip, problems, reading anew, run, delete) is tested once in
// `lib/channel-page.test.ts`.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MailItem } from '#lib/mail-log.ts';
import { signIn } from '#lib/testing/session.ts';
import { session } from '#lib/session.svelte.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import Page from './+page.svelte';
import { mailboxOf } from '#lib/testing/system.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const MAILBOX = mailboxOf();

const MAIL: MailItem = {
	id: 'mail-1',
	folder: 'INBOX',
	subject: 'Rechnung Oktober',
	sender: 'stadtwerke@example.test',
	sent_at: null,
	arrived_at: '2026-11-04T09:00:00Z',
	fetched_at: '2026-11-04T09:05:00Z',
	size: 2048,
	outcome: 'taken',
	reason: null,
	rule: 'Rechnungen',
	rule_id: 'r1',
	decided_at: '2026-11-04T09:05:00Z',
	later: false,
	documents: [{ id: 'doc-1', title: 'Stadtwerke – Oktober' }],
	documents_hidden: 0,
	steps: [],
	gone_at: null,
	forgotten: false,
	waiting: false,
	next_rule: null
};

describe('the page of a mailbox', () => {
	beforeEach(() => {
		signIn('admin');
		goTo('/ui/system/mailboxes/m1', { id: 'm1' });
	});

	afterEach(() => {
		session.clear();
		localStorage.clear();
	});

	it('shows the mails it fetched, a page of them', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes/m1': () => MAILBOX,
				'GET /api/v1/mailboxes/m1/mails': () => ({ items: [MAIL], total: 1, next_offset: null }),
				'GET /api/v1/mailboxes/m1/mails/summary': () => ({
					counts: { taken: 1 },
					rules: [],
					waiting: [],
					kept: 500
				})
			})
		);
		render(Page);
		const table = await screen.findByRole('table');
		expect(within(table).getByText('Rechnung Oktober')).toBeTruthy();
		expect(within(table).getByText('stadtwerke@example.test')).toBeTruthy();
	});
});
