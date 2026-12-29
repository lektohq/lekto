import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate, formatNumber } from '#lib/i18n.ts';
import { reasonText } from '#lib/reasons.ts';
import { documentTypeOf } from '#lib/testing/master-data.ts';
import { reasonOf } from '#lib/testing/reasons.ts';
import { LIMITS, type ConnectionTest } from '#lib/mailboxes.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { left } from '#lib/testing/layers.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import { FAR_EAST, fixedDate, settled } from '#lib/testing/time.ts';
import MailboxDialog from './MailboxDialog.svelte';
import {
	fakeApi,
	held,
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

/** The API of the dialog, `more` before it; each request is kept in `sent`. */
function serve(more: Routes = {}) {
	const routes: Routes = {
		'GET /api/v1/users': () => [
			{ id: 'erika', username: 'erika', display_name: 'Erika', active: true }
		],
		'GET /api/v1/document-types': () => [documentTypeOf({ id: 't1', name: 'Brief' })],
		'GET /api/v1/mailboxes/oauth': () => ({ redirect_uri: REDIRECT_URI }),
		[SIGN_IN]: () => ({ authorization_url: AT_PROVIDER }),
		'POST /api/v1/mailboxes/test': () => FOUND,
		'POST /api/v1/mailboxes': () => json(STORED, 201),
		[`PATCH /api/v1/mailboxes/${STORED.id}`]: () => STORED,
		[`DELETE /api/v1/mailboxes/${STORED.id}`]: () => noContent(),
		...more
	};
	vi.stubGlobal('fetch', fakeApi(recording(routes, sent)));
}

beforeEach(() => {
	signIn('admin', { id: 'erika', username: 'erika' });
	sent.length = 0;
	serve();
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
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
		await waitFor(() =>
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
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
		expect(screen.getByText(m.mail_password_keep(), { exact: false })).toBeTruthy();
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
		expect(screen.queryByText(m.mail_password_keep(), { exact: false })).toBeNull();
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

	it('offers every mail, however old, read or unread', async () => {
		const { user, onsaved } = await open(mailboxOf({ start: 'since_date', since: '2026-01-01' }));
		await toFetch(user);
		await choose(user, field(m.mail_start()), m.mail_start_all());
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(saved()).toMatchObject({ start: 'all', since: null });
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
			await waitFor(() => expect(assign).toHaveBeenCalledWith(AT_PROVIDER));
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
			await waitFor(() => expect(assign).toHaveBeenCalled());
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
			await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
			await waitFor(() => expect(assign).toHaveBeenCalledWith(AT_PROVIDER));
			expect(sent.map((call) => call.method)).toEqual(expect.arrayContaining(['PATCH', 'POST']));
			expect(sent.find((call) => call.method === 'PATCH')?.body).toMatchObject({
				name: 'Haushalt 2'
			});
		});

		it('asks nothing about what is stored once the sign-in fails', async () => {
			// The API answers with the name as it stores it.
			const named = { ...MICROSOFT, name: 'Haushalt neu' };
			serve({
				[`PATCH /api/v1/mailboxes/${STORED.id}`]: () => named,
				[SIGN_IN]: () => problem(500)
			});
			const failed = vi.spyOn(toast, 'error').mockReturnValue('');
			const user = userEvent.setup();
			open(MICROSOFT);
			const name = (await screen.findByLabelText(m.field_name())) as HTMLInputElement;
			await user.type(name, '  neu ');
			await user.click(await screen.findByRole('button', { name: m.mail_sign_in_again() }));
			await waitFor(() => expect(failed).toHaveBeenCalledOnce());
			expect(name.value).toBe(named.name);
			await user.keyboard('{Escape}');
			await left('dialog');
			expect(screen.queryByRole('alertdialog')).toBeNull();
		});

		it('keeps what is typed while it is saved, and asks about it', async () => {
			const saving = held();
			serve({
				[`PATCH /api/v1/mailboxes/${STORED.id}`]: saving.route,
				[SIGN_IN]: () => problem(500)
			});
			const failed = vi.spyOn(toast, 'error').mockReturnValue('');
			const user = userEvent.setup();
			open(MICROSOFT);
			const name = (await screen.findByLabelText(m.field_name())) as HTMLInputElement;
			await user.click(await screen.findByRole('button', { name: m.mail_sign_in_again() }));
			await waitFor(() => expect(saving.asked).toBe(1));
			await user.type(name, ' 2');
			saving.answer(MICROSOFT);
			await waitFor(() => expect(failed).toHaveBeenCalledOnce());
			expect(name.value).toBe(`${MICROSOFT.name} 2`);
			await user.keyboard('{Escape}');
			expect(await screen.findByRole('alertdialog')).toBeTruthy();
		});

		it.each([
			['it is saved', `PATCH /api/v1/mailboxes/${STORED.id}`, () => MICROSOFT],
			['the address is asked for', SIGN_IN, () => ({ authorization_url: AT_PROVIDER })]
		])(
			'sends nobody to the provider who went on while %s, and says so',
			async (_, route, answer) => {
				const waiting = held();
				serve({ [route]: waiting.route });
				const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
				const user = userEvent.setup();
				open(MICROSOFT);
				await user.click(await screen.findByRole('button', { name: m.mail_sign_in_again() }));
				await waitFor(() => expect(waiting.asked).toBe(1));
				cleanup();
				waiting.answer(answer());
				await settled();
				expect(assign).not.toHaveBeenCalled();
				expect(said).toHaveBeenCalledExactlyOnceWith(m.mail_sign_in_left({ name: MICROSOFT.name }));
			}
		);

		it('sends nobody to the provider who closed the dialog while it is saved', async () => {
			const saving = held();
			serve({ [`PATCH /api/v1/mailboxes/${STORED.id}`]: saving.route });
			vi.spyOn(toast, 'warning').mockImplementation(() => '');
			const user = userEvent.setup();
			open(MICROSOFT);
			await user.click(await screen.findByRole('button', { name: m.mail_sign_in_again() }));
			await waitFor(() => expect(saving.asked).toBe(1));
			await user.keyboard('{Escape}');
			await left('dialog');
			saving.answer(MICROSOFT);
			await settled();
			expect(assign).not.toHaveBeenCalled();
		});

		it('sends nobody to the provider who went on while a new mailbox was made', async () => {
			const making = held();
			serve({ 'POST /api/v1/mailboxes': making.route });
			const said = vi.spyOn(toast, 'warning').mockImplementation(() => '');
			const user = userEvent.setup();
			open(null);
			await user.type(await screen.findByLabelText(m.field_name()), 'Büro');
			await choose(user, screen.getByLabelText(m.mail_way()), 'Google');
			await user.type(screen.getByLabelText(m.mail_username()), 'office@example.test');
			await user.type(screen.getByLabelText(m.mail_client_id()), 'lekto-mail');
			await user.type(screen.getByLabelText(m.mail_client_secret()), 'secret');
			await user.click(submit(m.mail_create_and_sign_in({ provider: 'Google' })));
			await waitFor(() => expect(making.asked).toBe(1));
			cleanup();
			making.answer(json(mailboxOf({ name: 'Büro' }), 201));
			await settled();
			expect(sent.some(({ path }) => path.endsWith('/oauth/sign-in'))).toBe(false);
			expect(assign).not.toHaveBeenCalled();
			expect(said).toHaveBeenCalledExactlyOnceWith(m.mail_sign_in_left({ name: 'Büro' }));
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
			await waitFor(() => expect(onsaved).toHaveBeenCalled());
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
			await waitFor(() => expect(onsaved).toHaveBeenCalledWith(MICROSOFT));
			expect(assign).not.toHaveBeenCalled();
		});
	});
});
