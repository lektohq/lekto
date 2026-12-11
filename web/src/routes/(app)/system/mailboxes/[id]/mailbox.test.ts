// The page of a mailbox: its log page by page, the tip of its log names how many mails Lekto
// keeps, as the API says; a mailbox that is not there has one problem on the page.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import type { MailItem } from '#lib/mail-log.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { events } from '#lib/events.svelte.ts';
import { calls, fakeApi, noContent, notFound, problem } from '#lib/testing/api.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import Page from './+page.svelte';
import { mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';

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

const tip = () => screen.queryByRole('button', { name: m.hint_about({ name: m.mailbox_log() }) });

describe('the page of a mailbox', () => {
	beforeEach(() => {
		signIn('admin');
		goTo('/ui/system/mailboxes/m1', { id: 'm1' });
	});

	afterEach(() => {
		session.clear();
		localStorage.clear();
	});

	it('names in the log’s tip as many kept mails as the API', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes/m1': () => MAILBOX,
				'GET /api/v1/mailboxes/m1/mails': () => ({ items: [], total: 0, next_offset: null }),
				'GET /api/v1/mailboxes/m1/mails/summary': () => ({
					counts: {},
					rules: [],
					waiting: [],
					kept: 300
				})
			})
		);
		render(Page);
		const button = await screen.findByRole('button', {
			name: m.hint_about({ name: m.mailbox_log() })
		});
		await userEvent.setup().click(button);
		expect(await screen.findByText(m.mailbox_log_info({ kept: '300' }))).toBeTruthy();
	});

	it('loads once when it opens after the stream broke before', async () => {
		events.generation = 2; // two reconnects on earlier pages
		const api = fakeApi({
			'GET /api/v1/mailboxes/m1': () => MAILBOX,
			'GET /api/v1/mailboxes/m1/mails': () => ({ items: [], total: 0, next_offset: null }),
			'GET /api/v1/mailboxes/m1/mails/summary': () => ({
				counts: {},
				rules: [],
				waiting: [],
				kept: 300
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByText(m.mailbox_log());
		await settled();
		expect(calls(api).filter((call) => call === 'GET /api/v1/mailboxes/m1')).toHaveLength(1);
		events.generation = 0;
	});

	it('has no tip while the summary is not there', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes/m1': () => MAILBOX,
				'GET /api/v1/mailboxes/m1/mails': () => ({ items: [], total: 0, next_offset: null }),
				'GET /api/v1/mailboxes/m1/mails/summary': () => new Promise(() => {})
			})
		);
		render(Page);
		expect(await screen.findByText(m.mailbox_log())).toBeTruthy();
		expect(tip()).toBeNull();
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

	it('loads the log too when trying again brought the mailbox', async () => {
		let down = true;
		const api = fakeApi({
			'GET /api/v1/mailboxes/m1': () => (down ? problem(503) : MAILBOX),
			'GET /api/v1/mailboxes/m1/mails': () => ({ items: [MAIL], total: 1, next_offset: null }),
			'GET /api/v1/mailboxes/m1/mails/summary': () => ({
				counts: { taken: 1 },
				rules: [],
				waiting: [],
				kept: 500
			})
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		await screen.findByRole('alert');
		expect(calls(api).filter((call) => call.includes('/mails'))).toEqual([]);
		down = false;
		await userEvent.setup().click(screen.getByRole('button', { name: m.retry() }));
		const table = await screen.findByRole('table');
		expect(within(table).getByText('Rechnung Oktober')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('shows one problem for a mailbox that is not there, and asks for no log', async () => {
		const api = fakeApi({
			'GET /api/v1/mailboxes/m1': () => notFound('mailbox', 'm1')
		});
		vi.stubGlobal('fetch', api);
		render(Page);
		expect(await screen.findByRole('alert')).toBeTruthy();
		expect(screen.getAllByRole('alert')).toHaveLength(1);
		// In the page's own words, and no "Try again".
		expect(screen.getByText(m.mailbox_not_found())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.retry() })).toBeNull();
		expect(screen.queryByText(m.mailbox_log())).toBeNull();
		expect(calls(api).filter((call) => call.includes('/mails'))).toEqual([]);
	});

	it('goes back to the intake channels after deleting the mailbox in its dialog, as from its head', async () => {
		let gone = false;
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/mailboxes/m1': () => (gone ? notFound('mailbox', 'm1') : MAILBOX),
				'GET /api/v1/mailboxes/m1/mails': () => ({ items: [], total: 0, next_offset: null }),
				'GET /api/v1/mailboxes/m1/mails/summary': () => ({
					counts: {},
					rules: [],
					waiting: [],
					kept: 300
				}),
				'GET /api/v1/users': () => [],
				'GET /api/v1/document-types': () => [],
				'DELETE /api/v1/mailboxes/m1': () => {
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
			within(dialog).getByRole('button', { name: m.mailbox_delete_title({ name: MAILBOX.name }) })
		);
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/system?tab=intake'));
		expect(screen.queryByText(m.mailbox_not_found())).toBeNull();
	});
});
