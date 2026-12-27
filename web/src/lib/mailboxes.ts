/**
 * The mailboxes Lekto fetches from (System › Eingangskanäle › Mail): how a
 * mailbox's state reads, its interval and folders in words, and the form of its dialog as the
 * API takes it.
 */
import type { components } from '#lib/api/schema.ts';
import { formatMoment, formatNumber } from '#lib/i18n.ts';
import {
	fallbackBody,
	fallbackCaution,
	fallbackChoice,
	intervalLabel,
	lastRun,
	NOTHING,
	statusOf as channelStatusOf,
	type StatusTone
} from '#lib/intake-channels.ts';
import { m } from '#lib/paraglide/messages.js';
import { reasonText, type Reason } from '#lib/reasons.ts';

export type Mailbox = components['schemas']['MailboxOut'];
export type MailboxCreate = components['schemas']['MailboxCreate'];
export type MailboxPatch = components['schemas']['MailboxPatch'];
export type MailSecurity = components['schemas']['MailSecurity'];
export type FetchStart = components['schemas']['FetchStart'];
export type ConnectionTest = components['schemas']['ConnectionTestOut'];
type OAuthProvider = components['schemas']['OAuthProvider'];
type MailOAuthIn = components['schemas']['MailOAuthIn'];

export const INBOX = 'INBOX';
/** Characters at most, as the API takes them. */
export const LIMITS = {
	name: 100,
	host: 255,
	username: 320,
	password: 1000,
	clientId: 500,
	clientSecret: 1000,
	tenant: 100,
	url: 2000,
	/** One scope of a provider of one's own, and how many of them stand in the field. */
	scope: 200,
	scopes: 20,
	folder: 1000,
	/** The folders one mailbox looks in. */
	folders: 20
} as const;

/** The digits of the longest port, 65535. */
export const PORT_DIGITS = 5;

/** What the mailbox left out or could not do lately, why Lekto set its fallback to nothing, and
 * that it reads no further until a rule is switched on, as lines in the lane's yellow (web/DESIGN.md, "Intake channels"). */
export function cautions(mailbox: Mailbox): { key: string; text: string }[] {
	const { status } = mailbox;
	const found = fallbackCaution(mailbox.fallback_reason);
	if (status.held) found.push({ key: 'held', text: m.mail_held() });
	if (status.step_failed && status.step_failed_at) {
		found.push({
			key: 'step',
			text: m.mail_step_failed({
				when: formatMoment(status.step_failed_at),
				reason: reasonText(status.step_failed)
			})
		});
	}
	if (status.skipped && status.skipped_at) {
		found.push({
			key: 'skipped',
			text: m.mail_skipped({
				when: formatMoment(status.skipped_at),
				reason: reasonText(status.skipped)
			})
		});
	}
	return found;
}

/** The usual port of each kind of security. */
export const DEFAULT_PORTS: Record<MailSecurity, number> = { tls: 993, starttls: 143, none: 143 };

/** A folder as a person reads it: the inbox in their language, the rest as the server names it. */
export function folderLabel(name: string): string {
	return name.toUpperCase() === INBOX ? m.mail_folder_inbox() : name;
}

const STATUS_LABELS = {
	red: m.mail_status_failing,
	green: m.mail_status_ok,
	muted: m.mail_status_never
};

/** The state of a mailbox's fetches as its badge shows it; before them someone signs in where it
 * signs in with OAuth. */
export function statusOf(mailbox: Mailbox): { tone: StatusTone; label: string } {
	if (unsigned(mailbox)) return { tone: 'yellow', label: m.mail_not_signed_in() };
	return channelStatusOf(mailbox.status, STATUS_LABELS);
}

/** The line under a mailbox's name: server, folders, interval, the last fetch, counts. */
export function summaryOf(mailbox: Mailbox): string {
	const parts = [
		mailbox.host,
		mailbox.folders.map(folderLabel).join(', '),
		intervalLabel(mailbox.interval_minutes)
	];
	const { mails, documents } = mailbox.status;
	const last = lastRun(mailbox.status);
	if (last) parts.push(last);
	if (mails > 0)
		parts.push(m.mail_counts({ mails: formatNumber(mails), documents: formatNumber(documents) }));
	return parts.join(' · ');
}

/** Whether Lekto fetches it: not paused, and signed in for where it signs in with OAuth. */
export function ready(mailbox: Mailbox): boolean {
	return mailbox.enabled && !unsigned(mailbox);
}

/** Whether nobody signed in for it at its provider yet. */
function unsigned(mailbox: Mailbox): boolean {
	return !!mailbox.oauth && !mailbox.oauth.signed_in_at;
}

/** How a mailbox signs in: with a password, or through a provider. */
export type Way = 'password' | OAuthProvider;

/** The names of the providers Lekto knows. */
export const PROVIDER_NAMES = { google: 'Google', microsoft: 'Microsoft' } as const;
/** Microsoft's address for accounts of any organisation and personal ones. */
const ANY_TENANT = 'common';

/** What the dialog of a mailbox holds. */
export interface MailboxForm {
	name: string;
	host: string;
	port: string;
	security: MailSecurity;
	username: string;
	way: Way;
	/** Empty: the stored one stays (a mailbox being changed). */
	password: string;
	clientId: string;
	/** Empty: the stored one stays, as the password. */
	clientSecret: string;
	/** Microsoft's. */
	tenant: string;
	/** Of a provider of one's own. */
	authorizeUrl: string;
	tokenUrl: string;
	/** Separated by spaces. */
	scopes: string;
	folders: string[];
	interval: string;
	start: FetchStart;
	since: string;
	/** `NOTHING` or the id of the person everything is taken for. */
	fallback: string;
	bodyTypeId: string;
}

export function formOf(mailbox: Mailbox | null): MailboxForm {
	if (!mailbox) {
		return {
			name: '',
			host: '',
			port: String(DEFAULT_PORTS.tls),
			security: 'tls',
			username: '',
			way: 'password',
			password: '',
			...clientOf(null),
			folders: [INBOX],
			interval: '5',
			start: 'since_setup',
			since: '',
			fallback: NOTHING,
			bodyTypeId: ''
		};
	}
	return {
		name: mailbox.name,
		host: mailbox.host,
		port: String(mailbox.port),
		security: mailbox.security,
		username: mailbox.username,
		way: mailbox.oauth?.provider ?? 'password',
		password: '',
		...clientOf(mailbox.oauth),
		folders: [...mailbox.folders],
		interval: String(mailbox.interval_minutes),
		start: mailbox.start,
		since: mailbox.since ?? '',
		fallback: fallbackChoice(mailbox),
		bodyTypeId: mailbox.body_type_id ?? ''
	};
}

function clientOf(oauth: Mailbox['oauth']) {
	return {
		clientId: oauth?.client_id ?? '',
		clientSecret: '',
		tenant: oauth?.tenant ?? ANY_TENANT,
		authorizeUrl: oauth?.authorize_url ?? '',
		tokenUrl: oauth?.token_url ?? '',
		scopes: oauth?.scopes.join(' ') ?? ''
	};
}

/** Whether the provider's mail server is known: nobody enters one. */
export const serverKnown = (way: Way): boolean => way in PROVIDER_NAMES;

/** Whether the password the mailbox stores still counts for the form: one typed replaces it. */
export const passwordStored = (form: MailboxForm, stored: Mailbox | null): boolean =>
	form.way === 'password' && stored !== null && !stored.oauth;

/** Whether the client secret the mailbox stores still counts for the form: it goes only to the
 * client and the address it was given for. */
export function secretStored(form: MailboxForm, stored: Mailbox | null): boolean {
	const oauth = stored?.oauth;
	return (
		!!oauth &&
		stored.status.error?.code !== 'mail_oauth_unreadable' &&
		oauth.provider === form.way &&
		oauth.client_id === form.clientId.trim() &&
		(form.way !== 'custom' || oauth.token_url === form.tokenUrl.trim())
	);
}

/** Why the access someone signed in for no longer counts, where Lekto found that out. */
export function accessLost(mailbox: Mailbox | null): Reason | null {
	const error = mailbox?.oauth?.signed_in_at ? mailbox.status.error : null;
	return error?.code === 'mail_oauth_ended' || error?.code === 'mail_oauth_unreadable'
		? error
		: null;
}

/** Whether someone signs in at the provider before Lekto fetches with what the form holds: for a
 * new mailbox, and where the access is missing, has ended, or was given for another server, user
 * or client. */
export function needsSignIn(form: MailboxForm, stored: Mailbox | null): boolean {
	if (form.way === 'password') return false;
	if (!stored?.oauth?.signed_in_at || accessLost(stored)) return true;
	const same = (body: ReturnType<typeof oauthBody>) => JSON.stringify(body);
	const before = formOf(stored);
	return (
		same(oauthBody({ ...form, clientSecret: '' })) !== same(oauthBody(before)) ||
		form.username.trim() !== before.username ||
		(!serverKnown(form.way) &&
			(form.host.trim().toLowerCase() !== before.host.toLowerCase() ||
				Number(form.port) !== stored.port ||
				form.security !== before.security))
	);
}

/** Whether the form can be saved: everything it needs is there, with what the mailbox stores. */
export function complete(form: MailboxForm, stored: Mailbox | null): boolean {
	return (
		form.name.trim() !== '' &&
		form.username.trim() !== '' &&
		(serverKnown(form.way) || serverGiven(form)) &&
		signInGiven(form, stored) &&
		form.folders.length > 0 &&
		(form.start !== 'since_date' || form.since !== '')
	);
}

function serverGiven(form: MailboxForm): boolean {
	const port = Number(form.port);
	return form.host.trim() !== '' && Number.isInteger(port) && port >= 1 && port <= 65535;
}

function signInGiven(form: MailboxForm, stored: Mailbox | null): boolean {
	if (form.way === 'password') return form.password !== '' || passwordStored(form, stored);
	return (
		form.clientId.trim() !== '' &&
		(form.clientSecret.trim() !== '' || secretStored(form, stored)) &&
		(form.way !== 'custom' ||
			(form.authorizeUrl.trim() !== '' && form.tokenUrl.trim() !== '' && scopesFit(form)))
	);
}

const scopesOf = (form: MailboxForm): string[] => form.scopes.split(/\s+/).filter(Boolean);

const scopesFit = (form: MailboxForm): boolean => {
	const scopes = scopesOf(form);
	return scopes.length <= LIMITS.scopes && scopes.every((scope) => scope.length <= LIMITS.scope);
};

function settings(form: MailboxForm) {
	return {
		folders: form.folders,
		interval_minutes: Number(form.interval),
		start: form.start,
		since: form.start === 'since_date' ? form.since : null,
		...fallbackBody(form.fallback),
		body_type_id: form.bodyTypeId || null
	};
}

/** The client as the API takes it; the secret only when one was typed. */
function oauthBody(form: MailboxForm): MailOAuthIn {
	const secret = form.clientSecret.trim();
	return {
		provider: form.way as OAuthProvider,
		client_id: form.clientId.trim(),
		...(secret ? { client_secret: secret } : {}),
		...(form.way === 'microsoft' ? { tenant: form.tenant.trim() || ANY_TENANT } : {}),
		...(form.way === 'custom'
			? {
					authorize_url: form.authorizeUrl.trim(),
					token_url: form.tokenUrl.trim(),
					scopes: scopesOf(form)
				}
			: {})
	};
}

/** Where and as whom the mailbox signs in: the server only where the provider brings none, the
 * password only when one was typed. */
function connection(form: MailboxForm) {
	return {
		...(serverKnown(form.way)
			? {}
			: { host: form.host.trim(), port: Number(form.port), security: form.security }),
		username: form.username.trim(),
		...(form.way !== 'password'
			? { oauth: oauthBody(form) }
			: form.password
				? { password: form.password }
				: {})
	};
}

export function createBody(form: MailboxForm): MailboxCreate {
	return { name: form.name.trim(), ...connection(form), ...settings(form) };
}

/** Everything the form holds; the password or the client secret only when one was typed. */
export function patchBody(form: MailboxForm): MailboxPatch {
	return { name: form.name.trim(), ...connection(form), ...settings(form) };
}

/** The connection of the form as the test takes it (`POST /mailboxes/test`): a stored mailbox
 * without a typed password is tested with what it stores, its password or its access. */
export function testBody(form: MailboxForm, mailboxId: string | null) {
	const password = form.way === 'password' ? form.password : '';
	return {
		host: form.host.trim(),
		port: Number(form.port),
		security: form.security,
		username: form.username.trim(),
		...(password ? { password } : {}),
		...(mailboxId && !password ? { mailbox_id: mailboxId } : {})
	};
}

/** The port after the security changed: the new usual one where the old usual one stood. */
export function portAfter(form: MailboxForm, security: MailSecurity): string {
	return form.port === String(DEFAULT_PORTS[form.security])
		? String(DEFAULT_PORTS[security])
		: form.port;
}
