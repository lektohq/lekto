import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { LIMITS, type ConnectionTest } from '#lib/mailboxes.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { choose } from '#lib/testing/select.ts';
import { FAR_EAST, fixedDate } from '#lib/testing/time.ts';
import MailboxDialog from './MailboxDialog.svelte';
import { fakeApi, json, noContent, recording, type Routes, type Sent } from '#lib/testing/api.ts';
import { mailboxOf } from '#lib/testing/system.ts';

const sent: Sent[] = [];

const STORED = mailboxOf();

const FOUND: ConnectionTest = {
	ok: true,
	folders: ['INBOX', 'Archiv'],
	keywords: [],
	own_keywords: true,
	error: null
};

beforeEach(() => {
	signIn('admin', { id: 'erika', username: 'erika' });
	sent.length = 0;
	// Each request is kept in `sent`.
	const routes: Routes = {
		'GET /api/v1/users': () => [
			{ id: 'erika', username: 'erika', display_name: 'Erika', active: true }
		],
		'GET /api/v1/document-types': () => [],
		'POST /api/v1/mailboxes/test': () => FOUND,
		'POST /api/v1/mailboxes': () => json(STORED, 201),
		[`PATCH /api/v1/mailboxes/${STORED.id}`]: () => STORED,
		[`DELETE /api/v1/mailboxes/${STORED.id}`]: () => noContent()
	};
	vi.stubGlobal('fetch', fakeApi(recording(routes, sent)));
});

afterEach(() => {
	session.clear();
});

const testButton = () => screen.getByRole('button', { name: m.mail_test() }) as HTMLButtonElement;

async function fillConnection(user: ReturnType<typeof userEvent.setup>) {
	await user.type(screen.getByLabelText(m.field_name()), 'Haushalt');
	await user.type(screen.getByLabelText(m.mail_host()), 'imap.example.test');
	await user.type(screen.getByLabelText(m.mail_username()), 'haushalt@example.test');
}

describe('MailboxDialog', () => {
	it('takes the user name as typed: no capital, no correction', async () => {
		render(MailboxDialog, { open: true, mailbox: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		const name = await screen.findByLabelText(m.mail_username());
		expect(name.getAttribute('autocapitalize')).toBe('none');
		expect(name.getAttribute('autocorrect')).toBe('off');
	});

	it('tests a new mailbox once it knows where and as whom, then goes on to the folders', async () => {
		const user = userEvent.setup();
		render(MailboxDialog, { open: true, mailbox: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		expect(await screen.findByLabelText(m.mail_host())).toBeTruthy();
		await fillConnection(user);
		expect(testButton().disabled).toBe(true); // a new mailbox needs its password
		await user.type(screen.getByLabelText(m.mail_password()), 'secret');
		expect(testButton().disabled).toBe(false);
		// Each of the two it needs besides.
		for (const [label, text] of [
			[m.mail_host(), 'imap.example.test'],
			[m.mail_username(), 'haushalt@example.test']
		]) {
			await user.clear(screen.getByLabelText(label));
			expect(testButton().disabled, label).toBe(true);
			await user.type(screen.getByLabelText(label), text);
			expect(testButton().disabled, label).toBe(false);
		}
		await user.click(testButton());
		expect(await screen.findByText(m.mail_test_ok({ count: 2 }))).toBeTruthy();
		const test = sent.find((call) => call.path === '/api/v1/mailboxes/test');
		expect(test?.body).toEqual({
			host: 'imap.example.test',
			port: 993,
			security: 'tls',
			username: 'haushalt@example.test',
			password: 'secret'
		});
		// On to "Abruf", where the folders found are offered next to the inbox chosen already.
		expect(
			screen.getByRole('button', { name: m.mailbox_part_fetch(), pressed: true })
		).toBeTruthy();
		expect(screen.getByRole('checkbox', { name: 'Archiv' })).toBeTruthy();
		expect(screen.getByRole('checkbox', { name: m.mail_folder_inbox() })).toBeTruthy();
	});

	it('creates the mailbox from the form', async () => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		render(MailboxDialog, { open: true, mailbox: null, onsaved, ondeleted: vi.fn() });
		expect(await screen.findByLabelText(m.mail_host())).toBeTruthy();
		const create = screen.getByRole('button', { name: m.create() }) as HTMLButtonElement;
		await fillConnection(user);
		expect(create.disabled).toBe(true); // the password is still missing
		await user.type(screen.getByLabelText(m.mail_password()), 'secret');
		expect(create.disabled).toBe(false);
		await user.click(create);
		await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(sent.find((call) => call.path === '/api/v1/mailboxes')).toEqual({
			method: 'POST',
			path: '/api/v1/mailboxes',
			body: {
				name: 'Haushalt',
				host: 'imap.example.test',
				port: 993,
				security: 'tls',
				username: 'haushalt@example.test',
				password: 'secret',
				folders: ['INBOX'],
				interval_minutes: 5,
				start: 'since_setup',
				since: null,
				fallback: 'nothing',
				fallback_user_id: null,
				body_type_id: null
			}
		});
	});

	it('starts from a day on with today as the server counts it', async () => {
		fixedDate('2026-12-15T11:00:00Z', FAR_EAST); // there the 16th already
		const user = userEvent.setup();
		render(MailboxDialog, { open: true, mailbox: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		expect(await screen.findByLabelText(m.mail_host())).toBeTruthy();
		await fillConnection(user);
		await user.type(screen.getByLabelText(m.mail_password()), 'secret');
		await choose(user, screen.getByLabelText(m.mail_start()), 'since_date');
		await user.click(screen.getByRole('button', { name: m.create() }));
		await vi.waitFor(() =>
			expect(sent.find((call) => call.path === '/api/v1/mailboxes')?.body).toMatchObject({
				start: 'since_date',
				since: '2026-12-15'
			})
		);
	});

	it('tests and changes a stored mailbox without its password, which stays', async () => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		render(MailboxDialog, { open: true, mailbox: STORED, onsaved, ondeleted: vi.fn() });
		expect(await screen.findByLabelText(m.mail_host())).toBeTruthy();
		expect(testButton().disabled).toBe(false);
		await user.click(testButton());
		expect(await screen.findByText(m.mail_test_ok({ count: 2 }))).toBeTruthy();
		expect(sent.find((call) => call.path === '/api/v1/mailboxes/test')?.body).toEqual({
			host: 'imap.example.test',
			port: 993,
			security: 'tls',
			username: 'haushalt@example.test',
			mailbox_id: 'm1'
		});
		// A stored mailbox stays on the connection after its test.
		expect(
			screen.getByRole('button', { name: m.mailbox_part_connection(), pressed: true })
		).toBeTruthy();
		await user.clear(screen.getByLabelText(m.field_name()));
		await user.type(screen.getByLabelText(m.field_name()), 'Zuhause');
		await user.click(screen.getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
		const patch = sent.find((call) => call.method === 'PATCH');
		expect(patch?.path).toBe('/api/v1/mailboxes/m1');
		expect(patch?.body).toEqual({
			name: 'Zuhause',
			host: 'imap.example.test',
			port: 993,
			security: 'tls',
			username: 'haushalt@example.test',
			folders: ['INBOX'],
			interval_minutes: 5,
			start: 'since_setup',
			since: null,
			fallback: 'nothing',
			fallback_user_id: null,
			body_type_id: null
		});
	});

	it('takes at most the folders the API does, and says so', async () => {
		const user = userEvent.setup();
		const many = Array.from({ length: LIMITS.folders }, (_, n) => `Ordner ${n + 1}`);
		render(MailboxDialog, {
			open: true,
			mailbox: mailboxOf({ folders: many }),
			onsaved: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(screen.getByText(m.mailbox_part_fetch()).closest('button')!);
		await user.click(testButton());
		// The test found two folders more (FOUND); with 20 chosen, they cannot be chosen.
		const inbox = within((await screen.findByText(m.mail_folder_inbox())).closest('label')!);
		expect((inbox.getByRole('checkbox') as HTMLInputElement).disabled).toBe(true);
		expect(
			screen.getByText(m.mail_folders_max({ max: formatNumber(LIMITS.folders) }))
		).toBeTruthy();
	});

	it('forgets what the test of the connection found when a field it asks with changes', async () => {
		const user = userEvent.setup();
		render(MailboxDialog, { open: true, mailbox: STORED, onsaved: vi.fn(), ondeleted: vi.fn() });
		const found = () => screen.queryByText(m.mail_test_ok({ count: 2 }));
		const test = async () => {
			await user.click(testButton());
			expect(await screen.findByText(m.mail_test_ok({ count: 2 }))).toBeTruthy();
		};
		await test();
		await user.type(await screen.findByLabelText(m.mail_host()), 'x');
		expect(found()).toBeNull();
		await test();
		await user.type(screen.getByLabelText(m.mail_username()), 'x');
		expect(found()).toBeNull();
		await test();
		await user.type(screen.getByLabelText(m.mail_port()), '1');
		expect(found()).toBeNull();
		await test();
		await user.type(screen.getByLabelText(m.mail_password()), 'x');
		expect(found()).toBeNull();
		await test();
		await choose(user, screen.getByLabelText(m.mail_security()), 'starttls');
		expect(found()).toBeNull();
		// What the name or the fetching says changes nothing of the connection.
		await test();
		await user.type(screen.getByLabelText(m.field_name()), 'x');
		expect(found()).toBeTruthy();
	});
});
