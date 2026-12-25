import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatNumber } from '#lib/i18n.ts';
import { reasonText } from '#lib/reasons.ts';
import { documentTypeOf } from '#lib/testing/master-data.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { LIMITS, type ConnectionTest } from '#lib/mailboxes.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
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
		'GET /api/v1/document-types': () => [documentTypeOf({ id: 't1', name: 'Brief' })],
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

	const open = async (mailbox = STORED) => {
		const user = userEvent.setup();
		const onsaved = vi.fn();
		render(MailboxDialog, { open: true, mailbox, onsaved, ondeleted: vi.fn() });
		await screen.findByLabelText(m.mail_host());
		return { user, onsaved };
	};
	const toFetch = (user: ReturnType<typeof userEvent.setup>) =>
		user.click(screen.getByRole('button', { name: m.mailbox_part_fetch() }));
	const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
	const saved = () => sent.find((call) => call.method === 'PATCH')?.body;

	it('stores every field as changed', async () => {
		const { user, onsaved } = await open();
		await choose(user, field(m.mail_security()), m.mail_security_starttls());
		expect(field(m.mail_port()).value).toBe('143');
		await choose(user, field(m.mail_security()), m.mail_security_tls());
		expect(field(m.mail_port()).value).toBe('993');
		await choose(user, field(m.mail_security()), m.mail_security_none());
		for (const [label, text] of [
			[m.field_name(), 'Zuhause'],
			[m.mail_host(), 'mail.example.test'],
			[m.mail_port(), '1143'],
			[m.mail_username(), 'zuhause@example.test'],
			[m.mail_password(), 'geheim']
		]) {
			await user.clear(field(label));
			await user.type(field(label), text);
		}
		await user.click(testButton());
		await screen.findByText(m.mail_test_ok({ count: 2 }));
		await toFetch(user);
		await user.click(screen.getByRole('checkbox', { name: 'Archiv' }));
		await choose(user, field(m.mail_interval()), '15');
		await choose(user, field(m.mail_fallback()), 'erika');
		await choose(user, field(m.mail_start()), 'unread');
		expect(screen.queryByLabelText(m.mail_start_day())).toBeNull();
		await choose(user, field(m.mail_body_type()), 'Brief');
		await user.click(screen.getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(saved()).toEqual({
			name: 'Zuhause',
			host: 'mail.example.test',
			port: 1143,
			security: 'none',
			username: 'zuhause@example.test',
			password: 'geheim',
			folders: ['INBOX', 'Archiv'],
			interval_minutes: 15,
			start: 'unread',
			since: null,
			fallback: 'everything',
			fallback_user_id: 'erika',
			body_type_id: 't1'
		});
	});

	it('keeps the day to start from where "from a day" is chosen again', async () => {
		const { user, onsaved } = await open(mailboxOf({ start: 'since_date', since: '2026-01-05' }));
		await toFetch(user);
		await choose(user, field(m.mail_start()), 'unread');
		await choose(user, field(m.mail_start()), 'since_date');
		await user.click(screen.getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(saved()).toMatchObject({ since: '2026-01-05' });
	});

	it('names the day a stored mailbox was set up as a start', async () => {
		await open();
		expect(screen.queryByLabelText(m.mail_start_day())).toBeNull();
		const options = await optionsOf(field(m.mail_start()));
		expect(options[0].label).toBe(m.mail_start_since_setup({ day: formatDate(STORED.created_at) }));
	});

	it.each([
		['running', true, STORED],
		['paused', false, mailboxOf({ enabled: false })]
	])('offers to fetch a %s mailbox now only while it runs', async (_, enabled, mailbox) => {
		await open(mailbox);
		expect(screen.queryByRole('button', { name: m.mailbox_fetch() }) !== null).toBe(enabled);
		expect(screen.getByText(m.mail_password_keep())).toBeTruthy();
	});

	it('says why a test failed and stays on the connection', async () => {
		const error = reasonOf('mail_too_large', { subject: 'Fotos', size: 180, max: 134 });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/users': () => [],
				'GET /api/v1/document-types': () => [],
				'POST /api/v1/mailboxes/test': () => ({ ...FOUND, ok: false, folders: [], error })
			})
		);
		render(MailboxDialog, { open: true, mailbox: null, onsaved: vi.fn(), ondeleted: vi.fn() });
		const user = userEvent.setup();
		await screen.findByLabelText(m.mail_host());
		await fillConnection(user);
		await user.type(field(m.mail_password()), 'secret');
		await user.click(testButton());
		expect(await screen.findByText(reasonText(error).replace(/\s/g, ' '))).toBeTruthy();
		expect(
			screen.getByRole('button', { name: m.mailbox_part_connection(), pressed: true })
		).toBeTruthy();
		expect(screen.queryByText(m.mail_password_keep())).toBeNull();
	});

	it('offers a chosen folder the test did not find, and says that keywords are missing', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/users': () => [],
				'GET /api/v1/document-types': () => [],
				'POST /api/v1/mailboxes/test': () => ({ ...FOUND, own_keywords: false })
			})
		);
		const { user } = await open(mailboxOf({ folders: ['Alt'] }));
		await user.click(testButton());
		expect(await screen.findByText(m.mail_test_no_own_keywords())).toBeTruthy();
		await toFetch(user);
		expect(screen.getByRole('checkbox', { name: 'Alt' })).toBeTruthy();
		expect(screen.getByRole('checkbox', { name: 'Archiv' })).toBeTruthy();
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
