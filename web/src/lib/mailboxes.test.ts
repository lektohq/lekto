import { describe, expect, it } from 'vitest';
import { formatMoment } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Reason } from '#lib/reasons.ts';
import {
	complete,
	createBody,
	folderLabel,
	formOf,
	needsSignIn,
	patchBody,
	portAfter,
	cautions,
	ready,
	secretStored,
	statusOf,
	summaryOf,
	testBody,
	type Mailbox
} from './mailboxes.ts';
import { NOTHING } from '#lib/intake-channels.ts';
import { mailboxOf } from '#lib/testing/system.ts';

const MAILBOX = mailboxOf({
	name: 'Household',
	username: 'household@example.test',
	folders: ['INBOX', 'Rechnungen'],
	interval_minutes: 15,
	fallback: 'everything',
	fallback_user_id: 'u1',
	body_type_id: 't1'
});

describe('a mailbox in words', () => {
	it('names the inbox in the language of the UI, the rest as the server does', () => {
		expect(folderLabel('INBOX')).toBe(m.mail_folder_inbox());
		// IMAP reads its name in any case.
		expect(folderLabel('inbox')).toBe(m.mail_folder_inbox());
		expect(folderLabel('Rechnungen')).toBe('Rechnungen');
	});

	it('tells the state of its fetches', () => {
		expect(statusOf(MAILBOX)).toEqual({ tone: 'muted', label: m.mail_status_never() });
		const fine = {
			...MAILBOX,
			status: { ...MAILBOX.status, last_success_at: '2026-11-04T11:00:00Z' }
		};
		expect(statusOf(fine).tone).toBe('green');
		const failing = {
			...fine,
			status: { ...fine.status, error: { code: 'mail_login_failed' as const, params: {} } }
		};
		expect(statusOf(failing).tone).toBe('red');
		expect(summaryOf(MAILBOX)).toBe(
			`imap.example.test · ${m.mail_folder_inbox()}, Rechnungen · ${m.mail_interval_minutes({ count: 15 })}`
		);
	});
});

describe('the form of a mailbox', () => {
	it('starts with the defaults for a new one', () => {
		const form = formOf(null);
		expect([form.port, form.security, form.folders, form.interval, form.fallback]).toEqual([
			'993',
			'tls',
			['INBOX'],
			'5',
			NOTHING
		]);
		expect(complete(form, null)).toBe(false);
		const filled = { ...form, name: 'Mine', host: 'imap.test', username: 'me', password: 'pw' };
		expect(complete(filled, null)).toBe(true);
		expect(complete({ ...filled, start: 'since_date' }, null)).toBe(false);
		expect(complete({ ...filled, folders: [] }, null)).toBe(false);
		expect(createBody(filled)).toMatchObject({
			name: 'Mine',
			port: 993,
			password: 'pw',
			fallback: 'nothing',
			fallback_user_id: null,
			body_type_id: null,
			since: null
		});
	});

	it('keeps the stored password unless one is typed', () => {
		const form = formOf(MAILBOX);
		expect(form.fallback).toBe('u1');
		expect(complete(form, MAILBOX)).toBe(true);
		expect(patchBody(form)).not.toHaveProperty('password');
		expect(patchBody({ ...form, password: 'new' })).toMatchObject({ password: 'new' });
		expect(patchBody(form)).toMatchObject({
			fallback: 'everything',
			fallback_user_id: 'u1',
			body_type_id: 't1'
		});
	});

	it('tests the connection it holds, with the stored password unless one is typed', () => {
		const form = { ...formOf(MAILBOX), host: ' imap.test ', username: ' me ' };
		expect(testBody(form, 'm1')).toEqual({
			host: 'imap.test',
			port: 993,
			security: 'tls',
			username: 'me',
			mailbox_id: 'm1'
		});
		expect(testBody({ ...form, password: 'pw' }, 'm1')).toEqual({
			host: 'imap.test',
			port: 993,
			security: 'tls',
			username: 'me',
			password: 'pw'
		});
		expect(testBody(form, null)).not.toHaveProperty('mailbox_id');
	});

	it('moves the port along with the security where it was the usual one', () => {
		const form = formOf(null);
		expect(portAfter(form, 'starttls')).toBe('143');
		expect(portAfter({ ...form, port: '1993' }, 'starttls')).toBe('1993');
	});
});

const OWN = {
	provider: 'custom',
	client_id: 'lekto-mail',
	tenant: null,
	authorize_url: 'https://login.example.test/authorize',
	token_url: 'https://login.example.test/token',
	scopes: ['mail.read', 'offline_access'],
	signed_in_at: '2026-11-05T10:00:00Z'
} as const satisfies Mailbox['oauth'];
const SIGNED_IN = mailboxOf({ oauth: { ...OWN, scopes: [...OWN.scopes] } });
const UNSIGNED = mailboxOf({ oauth: { ...SIGNED_IN.oauth!, signed_in_at: null } });

describe('the port of a mailbox', () => {
	it('is one a server can have', () => {
		const savable = (port: string) => complete({ ...formOf(MAILBOX), port }, MAILBOX);
		expect(['1', '993', '65535'].map(savable)).toEqual([true, true, true]);
		expect(['', '0', '65536', '99.5', 'imap'].some(savable)).toBe(false);
	});
});

describe('a mailbox that signs in with OAuth', () => {
	it('is fetched once someone signed in for it', () => {
		expect(statusOf(UNSIGNED)).toEqual({ tone: 'yellow', label: m.mail_not_signed_in() });
		expect(statusOf(SIGNED_IN).tone).toBe('muted');
		expect([MAILBOX, SIGNED_IN, UNSIGNED].map(ready)).toEqual([true, true, false]);
		expect(ready({ ...SIGNED_IN, enabled: false })).toBe(false);
	});

	it('sends the client, and the secret only when one was typed', () => {
		const client = {
			provider: 'custom',
			client_id: 'lekto-mail',
			authorize_url: OWN.authorize_url,
			token_url: OWN.token_url,
			scopes: ['mail.read', 'offline_access']
		};
		const form = formOf(SIGNED_IN);
		expect(patchBody(form).oauth).toEqual(client);
		expect(patchBody({ ...form, clientSecret: ' s ', password: 'left over' })).toMatchObject({
			host: 'imap.example.test',
			oauth: { ...client, client_secret: 's' }
		});
		expect(patchBody({ ...form, password: 'left over' })).not.toHaveProperty('password');
		expect(testBody({ ...form, password: 'left over' }, 'm1')).toEqual({
			host: 'imap.example.test',
			port: 993,
			security: 'tls',
			username: 'haushalt@example.test',
			mailbox_id: 'm1'
		});
	});

	it('names no server where the provider brings one, and the tenant only for Microsoft', () => {
		const filled = {
			...formOf(null),
			name: 'Mine',
			username: 'me@example.test',
			clientId: 'lekto',
			clientSecret: 's'
		};
		const google = createBody({ ...filled, way: 'google' });
		expect(google).not.toHaveProperty('host');
		expect(google.oauth).toEqual({ provider: 'google', client_id: 'lekto', client_secret: 's' });
		const microsoft = { ...filled, way: 'microsoft' as const };
		expect(createBody(microsoft).oauth).toMatchObject({ tenant: 'common' });
		expect(createBody({ ...microsoft, tenant: ' ' }).oauth).toMatchObject({ tenant: 'common' });
		expect(complete(microsoft, null)).toBe(true);
		expect(complete({ ...microsoft, clientSecret: '' }, null)).toBe(false);
		expect(complete({ ...microsoft, way: 'custom' }, null)).toBe(false);
	});

	it('takes no more scopes than the API', () => {
		const form = formOf(SIGNED_IN);
		expect(complete({ ...form, scopes: Array(20).fill('a').join(' ') }, SIGNED_IN)).toBe(true);
		expect(complete({ ...form, scopes: Array(21).fill('a').join(' ') }, SIGNED_IN)).toBe(false);
		expect(complete({ ...form, scopes: 'a'.repeat(201) }, SIGNED_IN)).toBe(false);
	});

	it('asks for the secret again for another client or another address', () => {
		const form = formOf(SIGNED_IN);
		expect(secretStored(form, SIGNED_IN)).toBe(true);
		expect(complete(form, SIGNED_IN)).toBe(true);
		for (const other of [
			{ clientId: 'another' },
			{ tokenUrl: 'https://other.example.test/token' },
			{ way: 'google' as const }
		]) {
			expect(secretStored({ ...form, ...other }, SIGNED_IN)).toBe(false);
			expect(complete({ ...form, ...other }, SIGNED_IN)).toBe(false);
			expect(complete({ ...form, ...other, clientSecret: 's' }, SIGNED_IN)).toBe(true);
		}
		// Back to a password: it is not stored any more.
		expect(complete({ ...form, way: 'password' }, SIGNED_IN)).toBe(false);
		expect(complete({ ...form, way: 'password', password: 'pw' }, SIGNED_IN)).toBe(true);
	});

	it('needs a new sign-in where the access no longer counts', () => {
		const form = formOf(SIGNED_IN);
		expect(needsSignIn(form, SIGNED_IN)).toBe(false);
		expect(needsSignIn({ ...form, name: 'Other', clientSecret: 'new' }, SIGNED_IN)).toBe(false);
		for (const other of [
			{ host: 'imap.other.test' },
			{ port: '143' },
			{ security: 'starttls' as const },
			{ username: 'other@example.test' },
			{ clientId: 'another' },
			{ scopes: 'mail.read' }
		]) {
			expect(needsSignIn({ ...form, ...other }, SIGNED_IN)).toBe(true);
		}
		expect(needsSignIn({ ...form, way: 'password' }, SIGNED_IN)).toBe(false);
		expect(needsSignIn(formOf(UNSIGNED), UNSIGNED)).toBe(true);
		expect(needsSignIn({ ...formOf(null), way: 'google' }, null)).toBe(true);
		const failing = (code: Reason['code']) =>
			mailboxOf({
				oauth: SIGNED_IN.oauth,
				status: { error: { code, params: { provider: 'login.example.test' } } }
			});
		expect(needsSignIn(form, failing('mail_oauth_ended'))).toBe(true);
		// A new secret or a second try is enough for these.
		expect(needsSignIn(form, failing('mail_oauth_client_refused'))).toBe(false);
		expect(needsSignIn(form, failing('mail_oauth_unreachable'))).toBe(false);
	});
});

describe('what a mailbox left out or could not do', () => {
	it('says nothing while all went well', () => {
		expect(cautions(MAILBOX)).toEqual([]);
	});

	it('names the step that failed and the mail left out, with when', () => {
		const reason: Reason = { code: 'mail_server_error', params: { detail: 'no' } };
		const mailbox: Mailbox = {
			...MAILBOX,
			status: {
				...MAILBOX.status,
				step_failed_at: '2026-11-05T10:00:00Z',
				step_failed: reason,
				skipped_at: '2026-11-04T10:00:00Z',
				skipped: reason
			}
		};
		expect(cautions(mailbox).map((item) => item.key)).toEqual(['step', 'skipped']);
		const [step, skipped] = cautions(mailbox).map((item) => item.text);
		const said = m.reason_mail_server_error({ detail: 'no' });
		expect(step).toBe(
			m.mail_step_failed({ when: formatMoment('2026-11-05T10:00:00Z'), reason: said })
		);
		expect(skipped).toBe(
			m.mail_skipped({ when: formatMoment('2026-11-04T10:00:00Z'), reason: said })
		);
	});

	it('says that it reads no further until a rule is switched on', () => {
		const mailbox: Mailbox = { ...MAILBOX, status: { ...MAILBOX.status, held: true } };
		expect(cautions(mailbox)).toEqual([{ key: 'held', text: m.mail_held() }]);
	});

	it('says why Lekto took the fallback away, first', () => {
		const mailbox: Mailbox = {
			...MAILBOX,
			fallback: 'nothing',
			fallback_user_id: null,
			fallback_reason: { code: 'mail_fallback_person_gone', params: { user: 'anna' } },
			status: { ...MAILBOX.status, skipped_at: '2026-11-04T10:00:00Z', skipped: null }
		};
		expect(cautions(mailbox)).toEqual([
			{ key: 'fallback', text: m.reason_mail_fallback_person_gone({ user: 'anna' }) }
		]);
	});
});
