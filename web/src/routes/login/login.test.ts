// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import Page from './+page.svelte';
import { json, problem } from '#lib/testing/api.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

const signedIn = {
	user: { id: '0199a6c4-0000-7000-8000-000000000001', username: 'john', role: 'admin' },
	method: 'password',
	expires_at: '2026-10-09T12:00:00Z',
	csrf_token: 'token'
};

// Fresh each time.
const secondFactor = () =>
	problem(401, {
		detail: 'a one-time code is required',
		code: 'second_factor_required',
		second_factor_required: true
	});
const refused = () =>
	problem(401, { detail: 'invalid username or password', code: 'invalid_credentials' });

async function bodyOf(call: number): Promise<Record<string, unknown>> {
	return JSON.parse(await fetchMock.mock.calls[call][0].clone().text());
}

beforeEach(() => {
	fetchMock.mockReset();
	vi.mocked(goto).mockReset();
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	session.clear();
});

async function enterPassword() {
	const user = userEvent.setup();
	await user.type(screen.getByLabelText(m.login_username()), 'john');
	await user.type(screen.getByLabelText(m.login_password()), 'secret');
	await user.click(screen.getByRole('button', { name: m.login_submit() }));
	return user;
}

describe('sign-in page', () => {
	it('signs in and returns to the page the user came from', async () => {
		fetchMock.mockResolvedValueOnce(json(signedIn));
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });
		// The language and the look at the top are the page's banner.
		expect(screen.getByRole('banner')).toBeTruthy();

		await enterPassword();

		expect(await bodyOf(0)).toMatchObject({ username: 'john', password: 'secret', code: null });
		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
		expect(session.user?.username).toBe('john');
		expect(session.csrfToken).toBe('token');
	});

	it('starts the app afresh when another user signs in than this tab knew before', async () => {
		// Someone was signed in here; their session ended, the page was never reloaded.
		session.start({ ...signedIn, user: { ...signedIn.user, id: 'the-one-before' } } as never);
		session.clear();
		const replace = vi.fn();
		vi.stubGlobal('location', { ...window.location, replace });
		fetchMock.mockResolvedValueOnce(json(signedIn));
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });

		await enterPassword();

		// A full load.
		expect(replace).toHaveBeenCalledWith('/ui/inbox');
		expect(goto).not.toHaveBeenCalled();
	});

	it('goes on within the app when the same user signs in again', async () => {
		session.start(signedIn as never);
		session.clear();
		const replace = vi.fn();
		vi.stubGlobal('location', { ...window.location, replace });
		fetchMock.mockResolvedValueOnce(json(signedIn));
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });

		await enterPassword();

		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
		expect(replace).not.toHaveBeenCalled();
	});

	it('says when the password is wrong', async () => {
		fetchMock.mockResolvedValueOnce(refused());
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain(m.login_failed());
		expect(screen.getByLabelText(m.login_password()).getAttribute('aria-describedby')).toBe(
			'login-error'
		);
		expect(goto).not.toHaveBeenCalled();
	});

	it('asks for the second factor, then signs in with the code', async () => {
		fetchMock.mockResolvedValueOnce(secondFactor()).mockResolvedValueOnce(json(signedIn));
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		const code = await screen.findByLabelText(m.login_totp_label());
		expect(document.activeElement).toBe(code);
		await user.type(code, '123 456');
		await user.click(screen.getByRole('button', { name: m.login_submit() }));

		expect(await bodyOf(1)).toMatchObject({
			username: 'john',
			password: 'secret',
			code: '123456',
			recovery_code: null
		});
		expect(goto).toHaveBeenCalledWith('/ui/', { replace: true });
	});

	it('takes a recovery code instead', async () => {
		fetchMock.mockResolvedValueOnce(secondFactor()).mockResolvedValueOnce(refused());
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		await user.click(await screen.findByRole('button', { name: m.login_use_recovery() }));
		await user.type(screen.getByLabelText(m.login_recovery_label()), ' abcd-efgh ');
		await user.click(screen.getByRole('button', { name: m.login_submit() }));

		expect(await bodyOf(1)).toMatchObject({ code: null, recovery_code: 'abcd-efgh' });
		expect((await screen.findByRole('alert')).textContent).toContain(m.login_code_failed());
	});

	it('says why no code can be checked, and still takes a recovery code', async () => {
		fetchMock
			.mockResolvedValueOnce(secondFactor())
			.mockResolvedValueOnce(problem(409, { code: 'totp_secret_unreadable' }));
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		await user.type(await screen.findByLabelText(m.login_totp_label()), '123456');
		await user.click(screen.getByRole('button', { name: m.login_submit() }));

		expect((await screen.findByRole('alert')).textContent).toContain(
			m.reason_totp_secret_unreadable()
		);
		await user.click(screen.getByRole('button', { name: m.login_use_recovery() }));
		expect(screen.queryByRole('alert')).toBeNull();
		expect(screen.getByLabelText(m.login_recovery_label())).toBeTruthy();
	});

	it('shows how long to wait after too many attempts', async () => {
		fetchMock.mockResolvedValueOnce(
			problem(429, { detail: 'too many failed attempts; try again later' }, { 'retry-after': '30' })
		);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain(
			m.error_too_many({ seconds: 30 })
		);
	});

	it('shows the detail of other refusals', async () => {
		fetchMock.mockResolvedValueOnce(problem(503, { detail: 'database: down' }));
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain('database: down');
	});

	it('offers the identity provider only when one is configured', () => {
		const { unmount } = render(Page, { data: { next: '/ui/', oidc: null, error: null } });
		expect(screen.queryByRole('link', { name: /Authentik/ })).toBeNull();
		unmount();

		render(Page, { data: { next: '/ui/rules', oidc: 'Authentik', error: null } });
		const link = screen.getByRole('link', { name: m.login_oidc({ provider: 'Authentik' }) });
		expect(link.getAttribute('href')).toBe('/api/v1/auth/oidc/login?next=%2Fui%2Frules');
	});

	it('shows why the identity provider sign-in failed', () => {
		render(Page, { data: { next: '/ui/', oidc: 'SSO', error: 'denied' } });
		expect(screen.getByRole('alert').textContent).toContain(m.oidc_error_denied());
	});
});
