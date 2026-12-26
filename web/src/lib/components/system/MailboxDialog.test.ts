import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { LIMITS, type ConnectionTest } from '#lib/mailboxes.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { choose } from '#lib/testing/select.ts';
import MailboxDialog from './MailboxDialog.svelte';
import {
	fakeApi,
	json,
	noContent,
	problem,
	recording,
	type Routes,
	type Sent
} from '#lib/testing/api.ts';
import { mailboxOf } from '#lib/testing/system.ts';

const sent: Sent[] = [];

const STORED = mailboxOf();

const REDIRECT_URI = 'https://lekto.example.org/api/v1/mailboxes/oauth/callback';
const SIGN_IN = `POST /api/v1/mailboxes/${STORED.id}/oauth/sign-in`;
const AT_PROVIDER = 'https://login.example.test/authorize?state=x';

/** A mailbox at Microsoft someone signed in for. */
const MICROSOFT = mailboxOf({
	host: 'outlook.office365.com',
	oauth: {
		provider: 'microsoft',
		client_id: 'lekto-mail',
		tenant: 'common',
		authorize_url: null,
		token_url: null,
		scopes: [],
		signed_in_at: '2026-11-05T10:00:00Z'
	}
});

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
		'GET /api/v1/mailboxes/oauth': () => ({ redirect_uri: REDIRECT_URI }),
		[SIGN_IN]: () => ({ authorization_url: AT_PROVIDER }),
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

	it('offers every mail, however old, read or unread', async () => {
		const user = userEvent.setup();
		render(MailboxDialog, {
			open: true,
			mailbox: mailboxOf({ start: 'since_date', since: '2026-01-01' }),
			onsaved: vi.fn(),
			ondeleted: vi.fn()
		});
		await user.click(screen.getByText(m.mailbox_part_fetch()).closest('button')!);
		await choose(user, screen.getByLabelText(m.mail_start()), m.mail_start_all());
		await user.click(screen.getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(sent.some((call) => call.method === 'PATCH')).toBe(true));
		expect(sent.find((call) => call.method === 'PATCH')?.body).toMatchObject({
			start: 'all',
			since: null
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

	describe('with a provider', () => {
		const assign = vi.fn();

		beforeEach(() => {
			assign.mockClear();
			vi.stubGlobal('location', { ...window.location, assign });
		});

		const open = (mailbox: typeof STORED | null, onsaved = vi.fn()) => {
			render(MailboxDialog, { open: true, mailbox, onsaved, ondeleted: vi.fn() });
			return onsaved;
		};
		const button = (name: string) => screen.queryByRole('button', { name });
		const submit = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;

		it('creates the mailbox and leads to the provider', async () => {
			const user = userEvent.setup();
			const onsaved = open(null);
			await user.type(await screen.findByLabelText(m.field_name()), 'Büro');
			await choose(user, screen.getByLabelText(m.mail_way()), 'Microsoft');
			expect(screen.queryByLabelText(m.mail_host())).toBeNull();
			expect(screen.queryByLabelText(m.mail_password())).toBeNull();
			expect(await screen.findByText(REDIRECT_URI)).toBeTruthy();
			const create = submit(m.mail_create_and_sign_in({ provider: 'Microsoft' }));
			await user.type(screen.getByLabelText(m.mail_username()), 'office@example.test');
			await user.type(screen.getByLabelText(m.mail_client_id()), 'lekto-mail');
			expect(create.disabled).toBe(true); // the secret is still missing
			await user.type(screen.getByLabelText(m.mail_client_secret()), 'secret');
			await user.click(create);
			await vi.waitFor(() => expect(assign).toHaveBeenCalledWith(AT_PROVIDER));
			expect(onsaved).toHaveBeenCalled();
			const body = sent.find((call) => call.path === '/api/v1/mailboxes')?.body;
			expect(body).toMatchObject({
				name: 'Büro',
				username: 'office@example.test',
				oauth: {
					provider: 'microsoft',
					client_id: 'lekto-mail',
					client_secret: 'secret',
					tenant: 'common'
				}
			});
			expect(body).not.toHaveProperty('host');
		});

		it('takes the addresses of a provider of ones own, never without encryption', async () => {
			const user = userEvent.setup();
			open(mailboxOf({ security: 'none', port: 143 }));
			await choose(user, await screen.findByLabelText(m.mail_way()), m.mail_way_custom());
			expect(submit(m.mail_save_and_sign_in()).disabled).toBe(true);
			await user.type(screen.getByLabelText(m.mail_authorize_url()), 'https://login.test/a');
			await user.type(screen.getByLabelText(m.mail_token_url()), 'https://login.test/t');
			await user.type(screen.getByLabelText(m.mail_scopes()), 'imap  offline_access');
			await user.type(screen.getByLabelText(m.mail_client_id()), 'lekto-mail');
			await user.type(screen.getByLabelText(m.mail_client_secret()), 'secret');
			await user.click(submit(m.mail_save_and_sign_in()));
			await vi.waitFor(() => expect(assign).toHaveBeenCalled());
			expect(sent.find((call) => call.method === 'PATCH')?.body).toMatchObject({
				security: 'tls',
				oauth: {
					provider: 'custom',
					authorize_url: 'https://login.test/a',
					token_url: 'https://login.test/t',
					scopes: ['imap', 'offline_access']
				}
			});
		});

		it('saves a mailbox signed in for without leaving, and tests it with its access', async () => {
			const user = userEvent.setup();
			const onsaved = open(MICROSOFT);
			expect(await screen.findByText(m.mail_signed_in())).toBeTruthy();
			await user.click(testButton());
			expect(await screen.findByText(m.mail_test_ok({ count: 2 }))).toBeTruthy();
			expect(sent.find((call) => call.path === '/api/v1/mailboxes/test')?.body).toMatchObject({
				host: 'outlook.office365.com',
				mailbox_id: 'm1'
			});
			await user.click(submit(m.save()));
			await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
			expect(assign).not.toHaveBeenCalled();
			expect(sent.find((call) => call.method === 'PATCH')?.body).not.toHaveProperty(
				'oauth.client_secret'
			);
		});

		it('signs in again on demand, with what was typed stored first', async () => {
			const user = userEvent.setup();
			open(MICROSOFT);
			await user.type(await screen.findByLabelText(m.field_name()), ' 2');
			await user.click(await screen.findByRole('button', { name: m.mail_sign_in_again() }));
			await vi.waitFor(() => expect(assign).toHaveBeenCalledWith(AT_PROVIDER));
			expect(sent.map((call) => call.method)).toEqual(expect.arrayContaining(['PATCH', 'POST']));
			expect(sent.find((call) => call.method === 'PATCH')?.body).toMatchObject({
				name: 'Haushalt 2'
			});
		});

		it('wants a new sign-in for another user, and no test before it', async () => {
			const user = userEvent.setup();
			open(MICROSOFT);
			await user.type(await screen.findByLabelText(m.mail_username()), 'x');
			expect(submit(m.mail_save_and_sign_in_again()).disabled).toBe(false);
			expect(button(m.mail_sign_in_again())).toBeNull();
			expect(button(m.mail_test())).toBeNull();
			expect(button(m.mailbox_fetch())).toBeNull();
		});

		it('says that the provider ended the access', async () => {
			open(
				mailboxOf({
					...MICROSOFT,
					status: { error: { code: 'mail_oauth_ended', params: { provider: 'Microsoft' } } }
				})
			);
			expect(await screen.findByText(m.mail_access_ended({ provider: 'Microsoft' }))).toBeTruthy();
			expect(submit(m.mail_save_and_sign_in_again()).disabled).toBe(false);
			expect(button(m.mail_test())).toBeNull();
		});

		it('only saves where Lekto does not know its own address', async () => {
			vi.stubGlobal(
				'fetch',
				fakeApi(
					recording(
						{
							'GET /api/v1/users': () => [],
							'GET /api/v1/document-types': () => [],
							'GET /api/v1/mailboxes/oauth': () => ({ redirect_uri: null }),
							[`PATCH /api/v1/mailboxes/${STORED.id}`]: () => MICROSOFT
						},
						sent
					)
				)
			);
			const user = userEvent.setup();
			const onsaved = open(
				mailboxOf({ ...MICROSOFT, oauth: { ...MICROSOFT.oauth!, signed_in_at: null } })
			);
			expect(await screen.findByText(m.reason_mail_oauth_no_public_url())).toBeTruthy();
			expect(screen.getByText(m.mail_not_signed_in())).toBeTruthy();
			await user.click(submit(m.save()));
			await vi.waitFor(() => expect(onsaved).toHaveBeenCalled());
			expect(assign).not.toHaveBeenCalled();
		});

		it('keeps the mailbox where the way to the provider fails', async () => {
			vi.stubGlobal(
				'fetch',
				fakeApi(
					recording(
						{
							'GET /api/v1/users': () => [],
							'GET /api/v1/document-types': () => [],
							'GET /api/v1/mailboxes/oauth': () => ({ redirect_uri: REDIRECT_URI }),
							[`PATCH /api/v1/mailboxes/${STORED.id}`]: () => MICROSOFT,
							[SIGN_IN]: () => problem(422)
						},
						sent
					)
				)
			);
			const user = userEvent.setup();
			const onsaved = open(
				mailboxOf({ ...MICROSOFT, oauth: { ...MICROSOFT.oauth!, signed_in_at: null } })
			);
			await user.click(await screen.findByRole('button', { name: m.mail_save_and_sign_in() }));
			await vi.waitFor(() => expect(onsaved).toHaveBeenCalledWith(MICROSOFT));
			expect(assign).not.toHaveBeenCalled();
		});
	});
});
