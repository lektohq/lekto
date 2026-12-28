// Why it is built so: `.knowledge/closed/audit-frontend-lib-b.md`.
import { waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '#lib/api/client.ts';
import { CSRF_HEADER, setSessionHooks } from '#lib/api/fetch.ts';
import {
	badGateway,
	problem,
	type Routes,
	fakeApi,
	type Route,
	noContent,
	inTurn,
	calls,
	offline,
	sentTo,
	held
} from '#lib/testing/api.ts';
import { spaceOf } from '#lib/testing/master-data.ts';
import { meOf, sessionOf } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { connectSession, recheckSession, session } from './session.svelte.ts';

const ME = 'GET /api/v1/auth/me';
const PREFERENCES = 'PUT /api/v1/auth/me/preferences';

/** What the API answers now, by `METHOD /path`; a test changes it as the server does. */
let server: Routes;
let fetchMock: ReturnType<typeof fakeApi>;

/** `GET /auth/me` for the user `id`, with this token. */
const holding =
	(id: string, token: string): Route =>
	() =>
		meOf({ user: { id, username: id }, csrf_token: token });

/** The app read its session: the user `id`, whom the tab knows, with this token. */
async function signedInAs(id = 'jane', token = 'one') {
	session.start(sessionOf({ id }));
	server[ME] = holding(id, token);
	await session.load();
}

const stale = () =>
	problem(403, {
		detail: `the header ${CSRF_HEADER} is missing or wrong`,
		code: 'csrf_missing',
		params: { header: CSRF_HEADER }
	});

const events = { unauthorized: vi.fn(), replaced: vi.fn() };

beforeEach(() => {
	server = {};
	fetchMock = fakeApi(server);
	events.unauthorized.mockReset();
	events.replaced.mockReset();
	vi.stubGlobal('fetch', fetchMock);
	connectSession(events);
});

afterEach(() => {
	// The next test's tab knows the user of `meOf`, whoever this one's knew.
	session.start(sessionOf());
	session.clear();
	setSessionHooks(null);
});

describe('loading the session', () => {
	it('keeps the user object while nothing about the user changed', async () => {
		await signedInAs('jane', 'one');
		const first = session.user;
		server[ME] = holding('jane', 'two');
		await session.load();
		expect(session.user).toBe(first); // effects on `session.user` do not run again
		expect(session.csrfToken).toBe('two');
		server[ME] = () => meOf({ user: { ...first!, display_name: 'Jane Doe' } });
		await session.load();
		expect(session.user).not.toBe(first);
		expect(session.user?.display_name).toBe('Jane Doe');
	});

	it('knows the currency of the instance', async () => {
		server[ME] = () => meOf({ currency: 'CHF' });
		await session.load();
		expect(session.currency).toBe('CHF');
	});

	it('keeps the version of Lekto until the session ends', async () => {
		await signedInAs();
		expect(session.version).toBe('0.8.0');
		session.clear();
		expect(session.version).toBeNull();
	});
});

describe('a proxy answering for a Lekto that is not there', () => {
	// A 502 of the proxy while the API restarts is no sign-out.
	it('keeps user and token when the session cannot be read', async () => {
		await signedInAs();
		const user = session.user;
		server[ME] = badGateway;

		await expect(session.load()).rejects.toMatchObject({ status: 502 });

		expect(session.user).toBe(user);
		expect(session.csrfToken).toBe('one');
		expect(session.version).toBe('0.8.0');
	});

	it('ends the session only on the word of the API', async () => {
		await signedInAs();
		server[ME] = () => problem(401);

		expect(await session.load()).toBeNull(); // no account: nothing to show

		expect(session.user).toBeNull();
		expect(session.csrfToken).toBeNull();
	});

	it('leaves the app as it is when the stream asks who is signed in', async () => {
		await signedInAs();
		server[ME] = badGateway;

		await recheckSession();

		expect(session.user?.id).toBe('jane');
		expect(events.unauthorized).not.toHaveBeenCalled();
		expect(events.replaced).not.toHaveBeenCalled();
	});

	it('stays signed in while the server did not sign out', async () => {
		await signedInAs();
		server['POST /api/v1/auth/logout'] = badGateway;

		await expect(session.logout()).rejects.toMatchObject({ status: 502 });

		expect(session.user?.id).toBe('jane');
		expect(session.csrfToken).toBe('one');
	});

	it('forgets the session once the server signed out, or says it has gone', async () => {
		for (const answer of [noContent, () => problem(401)]) {
			await signedInAs();
			server['POST /api/v1/auth/logout'] = answer;
			await session.logout();
			expect(session.user).toBeNull();
			expect(session.csrfToken).toBeNull();
		}
	});
});

describe('a stale CSRF token', () => {
	it('is fetched anew for the same user, and the change is repeated', async () => {
		await signedInAs('jane', 'old');
		server['POST /api/v1/spaces'] = inTurn(stale, () => spaceOf({ id: 'home' }));
		server[ME] = holding('jane', 'new');

		const { response } = await api.POST('/api/v1/spaces', { body: { name: 'Bills' } });

		expect(response.status).toBe(201);
		expect(fetchMock.mock.lastCall![0].headers.get(CSRF_HEADER)).toBe('new');
		expect(events.replaced).not.toHaveBeenCalled();
	});

	it('keeps the refusal when a proxy answers for the token that is asked anew', async () => {
		await signedInAs();
		server['POST /api/v1/spaces'] = stale;
		server[ME] = badGateway;

		const { response } = await api.POST('/api/v1/spaces', { body: { name: 'Bills' } });

		expect(response.status).toBe(403);
		expect(session.user?.id).toBe('jane');
	});

	it('never repeats a change as someone who signed in in another tab', async () => {
		await signedInAs('jane', 'old');
		server['POST /api/v1/spaces'] = stale;
		server[ME] = holding('erika', 'theirs');

		const { response } = await api.POST('/api/v1/spaces', { body: { name: 'Bills' } });

		expect(response.status).toBe(403);
		expect(calls(fetchMock)).toEqual([ME, 'POST /api/v1/spaces', ME]);
		expect(events.replaced).toHaveBeenCalledOnce();
	});
});

describe('another user in the same tab', () => {
	it('is told apart from the one the tab knew before, also after the session ended', async () => {
		await signedInAs();
		session.clear();
		session.start(sessionOf({ id: 'jane' }));
		expect(session.another).toBe(false);

		session.clear();
		session.start(sessionOf({ id: 'erika' }));
		expect(session.another).toBe(true);

		// Signing in again as the same person is no change.
		session.clear();
		session.start(sessionOf({ id: 'erika' }));
		expect(session.another).toBe(false);
	});
});

describe('asking anew who is signed in', () => {
	it('changes nothing while the same user is signed in', async () => {
		await signedInAs();
		const user = session.user;
		server[ME] = holding('jane', 'two');

		await recheckSession();

		expect(session.user).toBe(user);
		expect(session.csrfToken).toBe('two');
		expect(events.replaced).not.toHaveBeenCalled();
		expect(events.unauthorized).not.toHaveBeenCalled();
	});

	it('follows the same user whose role changed, without starting afresh', async () => {
		await signedInAs();
		expect(session.may('manage:tags')).toBe(false);
		server[ME] = () =>
			meOf({
				user: { id: 'jane', username: 'jane', role: 'admin' },
				rights: ['manage:tags'],
				csrf_token: 'two'
			});

		await recheckSession();

		expect(session.isAdmin).toBe(true);
		expect(session.may('manage:tags')).toBe(true);
		expect(session.csrfToken).toBe('two');
		expect(events.replaced).not.toHaveBeenCalled();
	});

	it('starts afresh when another user holds the session now', async () => {
		await signedInAs();
		server[ME] = holding('erika', 'theirs');

		await recheckSession();

		expect(events.replaced).toHaveBeenCalledTimes(1);
		expect(events.unauthorized).not.toHaveBeenCalled();
	});

	it('starts afresh when a page loads for someone else than the tab knew, and goes on no further', async () => {
		await signedInAs();
		session.clear();
		server[ME] = holding('erika', 'theirs');
		const goesOn = vi.fn();
		void session.load().then(goesOn, goesOn);
		await waitFor(() => expect(events.replaced).toHaveBeenCalledOnce());
		await settled(fetchMock);
		expect(goesOn).not.toHaveBeenCalled();
		expect(session.user).toBeNull();
		// The browser brings the page back all the same: it starts afresh again.
		await recheckSession();
		expect(events.replaced).toHaveBeenCalledTimes(2);
		expect(events.unauthorized).not.toHaveBeenCalled();
	});

	it('leads to signing in when the session is gone', async () => {
		await signedInAs();
		server[ME] = () => problem(401);

		await recheckSession();

		expect(session.user).toBeNull();
		expect(events.unauthorized).toHaveBeenCalledTimes(1);
		expect(events.replaced).not.toHaveBeenCalled();
	});

	it('keeps the user while the API is not reachable', async () => {
		await signedInAs();
		server[ME] = offline;

		await expect(recheckSession()).resolves.toBeUndefined();

		expect(session.user?.id).toBe('jane');
		expect(events.replaced).not.toHaveBeenCalled();
		expect(events.unauthorized).not.toHaveBeenCalled();
	});

	it('asks once when two occasions come together', async () => {
		await signedInAs();
		server[ME] = holding('erika', 'theirs');

		await Promise.all([recheckSession(), recheckSession()]);

		// One request beside the one that signed in, one fresh start.
		expect(fetchMock).toHaveBeenCalledTimes(2);
		expect(events.replaced).toHaveBeenCalledTimes(1);
	});

	it('follows a right taken away, once the API refuses a call for it', async () => {
		server[ME] = () => meOf({ rights: ['manage:intake', 'manage:tags'] });
		await session.load();
		expect(session.may('manage:intake')).toBe(true);
		server['GET /api/v1/mailboxes'] = () =>
			problem(403, { code: 'right_missing', params: { right: 'manage:intake' } });
		// As many rights as before, one of them another.
		server[ME] = () => meOf({ rights: ['manage:tags', 'manage:contacts'] });

		const { response } = await api.GET('/api/v1/mailboxes');

		expect(response.status).toBe(403);
		await waitFor(() => expect(session.may('manage:intake')).toBe(false));
		expect(session.may('manage:tags')).toBe(true);
		expect(session.may('manage:contacts')).toBe(true);
		expect(fetchMock).toHaveBeenCalledTimes(3);
		expect(events.replaced).not.toHaveBeenCalled();
	});

	it('leaves nothing of the user once the session is cleared', async () => {
		server[ME] = () =>
			meOf({
				rights: ['manage:tags'],
				lekto_version: '1.2.3',
				shortcut_url: 'https://example.com/shortcut',
				preferences: { character_keys: false }
			});
		await session.load();

		session.clear();

		expect({
			user: session.user,
			rights: [...session.rights],
			version: session.version,
			shortcutUrl: session.shortcutUrl,
			characterKeys: session.characterKeys,
			csrfToken: session.csrfToken,
			may: session.may('manage:tags')
		}).toEqual({
			user: null,
			rights: [],
			version: null,
			shortcutUrl: null,
			characterKeys: true,
			csrfToken: null,
			may: false
		});
	});

	it('is signed out once the API refuses a call for want of a session', async () => {
		await signedInAs();
		server['GET /api/v1/mailboxes'] = () => problem(401);

		await api.GET('/api/v1/mailboxes');

		expect(session.user).toBeNull();
		expect(events.unauthorized).toHaveBeenCalledOnce();
	});

	it('tells no one when nobody was signed in before', async () => {
		server[ME] = holding('u1', 'one');

		await recheckSession();

		expect(session.user?.id).toBe('u1');
		expect(events.replaced).not.toHaveBeenCalled();
	});
});

describe('the shortcuts of a single key', () => {
	it('follow the user, on by default', async () => {
		expect(session.characterKeys).toBe(true);
		server[ME] = () => meOf({ preferences: { character_keys: false } });
		await session.load();
		expect(session.characterKeys).toBe(false);
		session.clear();
		expect(session.characterKeys).toBe(true);
	});

	it('switch at once and stay so once the server keeps it', async () => {
		server[PREFERENCES] = () => ({ character_keys: false });
		const saving = session.setCharacterKeys(false);
		expect(session.characterKeys).toBe(false);
		await saving;
		expect(await sentTo(fetchMock, PREFERENCES)).toEqual({ character_keys: false });
		expect(session.characterKeys).toBe(false);
	});

	it('switch back when the server does not keep it', async () => {
		server[PREFERENCES] = () => problem(500);
		await expect(session.setCharacterKeys(false)).rejects.toThrow();
		expect(session.characterKeys).toBe(true);
	});

	it('switch back to what the server has when two changes fail one after the other', async () => {
		const late = held();
		server[PREFERENCES] = late.route;
		const changes = [session.setCharacterKeys(false), session.setCharacterKeys(true)];
		await waitFor(() => expect(late.asked).toBe(2));
		for (const at of [0, 1]) {
			late.answer(problem(500), at);
			await expect(changes[at]).rejects.toThrow();
		}
		expect(session.characterKeys).toBe(true);
	});

	it('of the next user stay when the answer to a change of the one before comes late', async () => {
		const late = held();
		server[PREFERENCES] = late.route;
		const off = session.setCharacterKeys(false);
		await waitFor(() => expect(late.asked).toBe(1));
		session.clear();
		expect(session.characterKeys).toBe(true);
		late.answer({ character_keys: false });
		await off;
		expect(session.characterKeys).toBe(true);
	});

	it('keep the last choice when the answer to an earlier one comes late', async () => {
		const late = held();
		server[PREFERENCES] = late.route;
		const off = session.setCharacterKeys(false);
		const on = session.setCharacterKeys(true);
		await waitFor(() => expect(late.asked).toBe(2));
		late.answer({ character_keys: true }, 1);
		await on;
		late.answer({ character_keys: false });
		await off;
		expect(session.characterKeys).toBe(true);
	});

	it('keep a change on its way when the session is read anew meanwhile', async () => {
		const late = held();
		server[PREFERENCES] = late.route;
		const off = session.setCharacterKeys(false);
		await waitFor(() => expect(late.asked).toBe(1));
		server[ME] = () => meOf({ preferences: { character_keys: true } });
		await session.load();
		expect(session.characterKeys).toBe(false);
		late.answer({ character_keys: false });
		await off;
		expect(session.characterKeys).toBe(false);
	});

	it('keep a change the session was asked for before and answers only after', async () => {
		const late = held();
		server[ME] = late.route;
		const reading = session.load();
		await waitFor(() => expect(late.asked).toBe(1));
		server[PREFERENCES] = () => ({ character_keys: false });
		await session.setCharacterKeys(false);
		late.answer(meOf({ preferences: { character_keys: true } }));
		await reading;
		expect(session.characterKeys).toBe(false);
	});
});
