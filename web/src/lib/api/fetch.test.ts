import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { json } from '#lib/testing/api.ts';
import { ForeignAnswer } from './problem.ts';
import { apiFetch, CSRF_HEADER, isChange, setSessionHooks, type SessionHooks } from './fetch.ts';

const ORIGIN = location.origin;
// The API's answer to a change without the current token: the code is what counts.
const stale = (detail = `the header ${CSRF_HEADER} is missing or wrong`): Response =>
	json(
		{
			type: 'about:blank',
			title: 'Error',
			status: 403,
			detail,
			reason: { code: 'csrf_missing', params: { header: CSRF_HEADER } }
		},
		403
	);
const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

function problem(status: number, detail: string): Response {
	return json({ type: 'about:blank', title: 'Error', status, detail }, status);
}

function hooks(overrides: Partial<SessionHooks> = {}): SessionHooks {
	return {
		csrfToken: () => 'token-1',
		refreshCsrfToken: vi.fn(async () => 'token-2'),
		unauthorized: vi.fn(),
		rightRefused: vi.fn(),
		...overrides
	};
}

beforeEach(() => {
	fetchMock.mockReset();
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	setSessionHooks(null);
});

describe('apiFetch', () => {
	it('sends the CSRF token on changes only', async () => {
		setSessionHooks(hooks());
		fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`, { method: 'POST', body: '{}' }));
		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`));

		expect(fetchMock.mock.calls[0][0].headers.get(CSRF_HEADER)).toBe('token-1');
		expect(fetchMock.mock.calls[1][0].headers.get(CSRF_HEADER)).toBeNull();
	});

	it('keeps the token from other sites', async () => {
		setSessionHooks(hooks());
		fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
		await apiFetch(new Request('https://elsewhere.example/hook', { method: 'POST', body: '{}' }));
		expect(fetchMock.mock.calls[0][0].headers.get(CSRF_HEADER)).toBeNull();
	});

	it('sends cookies of this site', async () => {
		fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`));
		expect(fetchMock.mock.calls[0][0].credentials).toBe('same-origin');
	});

	it('retries a change once with a fresh token when the token went stale', async () => {
		const session = hooks();
		setSessionHooks(session);
		fetchMock
			.mockResolvedValueOnce(stale())
			.mockResolvedValueOnce(new Response('{"id":1}', { status: 201 }));

		const response = await apiFetch(
			new Request(`${ORIGIN}/api/v1/spaces`, { method: 'POST', body: '{"name":"a"}' })
		);

		expect(response.status).toBe(201);
		expect(session.refreshCsrfToken).toHaveBeenCalledOnce();
		const retried = fetchMock.mock.calls[1][0];
		expect(retried.headers.get(CSRF_HEADER)).toBe('token-2');
		expect(await retried.text()).toBe('{"name":"a"}');
	});

	it('knows the stale token by the reason’s code, not by the sentence', async () => {
		const session = hooks();
		setSessionHooks(session);
		// Another wording of the same reason: still retried.
		fetchMock
			.mockResolvedValueOnce(stale('Send the token of your session.'))
			.mockResolvedValueOnce(new Response(null, { status: 204 }));
		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`, { method: 'POST', body: '{}' }));
		expect(session.refreshCsrfToken).toHaveBeenCalledOnce();

		// A sentence that names the header without that reason: not retried.
		fetchMock.mockReset();
		fetchMock.mockResolvedValue(problem(403, `the header ${CSRF_HEADER} is missing or wrong`));
		const response = await apiFetch(
			new Request(`${ORIGIN}/api/v1/spaces`, { method: 'POST', body: '{}' })
		);
		expect(response.status).toBe(403);
		expect(fetchMock).toHaveBeenCalledOnce();
		expect(session.refreshCsrfToken).toHaveBeenCalledOnce();
	});

	it('does not retry other refusals', async () => {
		const session = hooks();
		setSessionHooks(session);
		fetchMock.mockResolvedValue(problem(403, 'Only administrators may do this.'));

		const response = await apiFetch(
			new Request(`${ORIGIN}/api/v1/users`, { method: 'POST', body: '{}' })
		);

		expect(response.status).toBe(403);
		expect(fetchMock).toHaveBeenCalledOnce();
		expect(session.refreshCsrfToken).not.toHaveBeenCalled();
	});

	it('gives up when no fresh token comes', async () => {
		setSessionHooks(hooks({ refreshCsrfToken: async () => null }));
		fetchMock.mockResolvedValue(stale());

		const response = await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`, { method: 'DELETE' }));

		expect(response.status).toBe(403);
		expect(fetchMock).toHaveBeenCalledOnce();
	});

	it.each(['right_missing', 'admins_only'])('reports a call refused with %s', async (code) => {
		const session = hooks();
		setSessionHooks(session);
		const refused = () => json({ status: 403, reason: { code, params: {} } }, 403);
		fetchMock.mockImplementation(async () => refused());

		const response = await apiFetch(new Request(`${ORIGIN}/api/v1/mailboxes`));
		expect(session.rightRefused).toHaveBeenCalledOnce();
		// The caller still reads the reason.
		expect((await response.json()).reason.code).toBe(code);

		await apiFetch(new Request(`${ORIGIN}/api/v1/mailboxes`, { method: 'POST', body: '{}' }));
		expect(session.rightRefused).toHaveBeenCalledTimes(2);
		expect(session.refreshCsrfToken).not.toHaveBeenCalled();

		// The answer to the retry counts, too.
		fetchMock.mockResolvedValueOnce(stale());
		await apiFetch(new Request(`${ORIGIN}/api/v1/mailboxes`, { method: 'POST', body: '{}' }));
		expect(session.rightRefused).toHaveBeenCalledTimes(3);
	});

	it('reports no right for another refusal', async () => {
		const session = hooks();
		setSessionHooks(session);
		fetchMock.mockResolvedValueOnce(
			json({ status: 403, reason: { code: 'editors_only', params: {} } }, 403)
		);
		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`, { method: 'POST', body: '{}' }));
		fetchMock.mockResolvedValueOnce(new Response('Forbidden', { status: 403 }));
		await apiFetch(new Request(`${ORIGIN}/api/v1/spaces`));
		expect(session.rightRefused).not.toHaveBeenCalled();
	});

	it('takes a page for no answer of the API: a proxy asks to sign in there', async () => {
		const page = (status: number) =>
			new Response('<title>Sign in</title>', {
				status,
				headers: { 'content-type': 'text/html; charset=utf-8' }
			});
		fetchMock.mockResolvedValueOnce(page(200)).mockResolvedValueOnce(page(502));
		const ask = () => apiFetch(new Request(`${ORIGIN}/api/v1/spaces`));
		await expect(ask()).rejects.toBeInstanceOf(ForeignAnswer);
		expect((await ask()).status).toBe(502); // a refusal says itself what it is
	});

	it('reports an expired session', async () => {
		const session = hooks();
		setSessionHooks(session);
		fetchMock.mockResolvedValue(problem(401, 'Not signed in.'));

		await apiFetch(new Request(`${ORIGIN}/api/v1/documents`));

		expect(session.unauthorized).toHaveBeenCalledOnce();
	});

	it.each(['/api/v1/auth/login', '/api/v1/auth/me', '/api/v1/auth/logout'])(
		'treats 401 from %s as part of signing in or out',
		async (path) => {
			const session = hooks();
			setSessionHooks(session);
			fetchMock.mockResolvedValue(problem(401, 'Wrong user name or password.'));

			await apiFetch(new Request(`${ORIGIN}${path}`, { method: 'POST', body: '{}' }));

			expect(session.unauthorized).not.toHaveBeenCalled();
		}
	);
});

describe('isChange', () => {
	it.each([
		['GET', false],
		['head', false],
		['OPTIONS', false],
		['POST', true],
		['PATCH', true],
		['PUT', true],
		['DELETE', true]
	])('%s → %s', (method, expected) => {
		expect(isChange(method)).toBe(expected);
	});
});
