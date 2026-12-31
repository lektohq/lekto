// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { home } from '#lib/navigation.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';
import { problem, fakeApi, offline, type Route, inTurn, sentTo } from '#lib/testing/api.ts';
import { meOf, sessionOf } from '#lib/testing/session.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const LOGIN = 'POST /api/v1/auth/login';
let fetchMock: ReturnType<typeof fakeApi>;

/** The API, which answers one attempt to sign in after the other with these. */
function serve(...answers: Route[]) {
	fetchMock = fakeApi({ [LOGIN]: inTurn(...answers) });
	vi.stubGlobal('fetch', fetchMock);
}

const signedIn = () => sessionOf({ role: 'admin' });

// Fresh each time.
const secondFactor = () =>
	problem(401, {
		detail: 'a one-time code is required',
		code: 'second_factor_required',
		second_factor_required: true
	});
const refused = () =>
	problem(401, { detail: 'invalid username or password', code: 'invalid_credentials' });

beforeEach(() => {
	vi.mocked(goto).mockReset();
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

describe('before the sign-in page shows', () => {
	/** What it loads at `/ui/login?next=…`, for whom the API says is signed in. */
	function loaded(next: string, me: Route) {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/me': me,
				'GET /api/v1/auth/oidc': () => ({ enabled: true, display_name: 'Muster ID' })
			})
		);
		const url = new URL(`http://lekto/ui/login?next=${encodeURIComponent(next)}`);
		return load({ url } as Parameters<typeof load>[0]);
	}

	// Another site as an address, and as a path a browser takes for one.
	const ELSEWHERE = ['https://muster.example/ui/', '//muster.example/ui/'];

	it('who is signed in already goes on to the page they came from', async () => {
		await expect(loaded('/ui/rules?tab=mail', () => meOf())).rejects.toMatchObject({
			status: 307,
			location: '/ui/rules?tab=mail'
		});
	});

	it.each(ELSEWHERE)('nobody signed in is led to another site (%s)', async (next) => {
		await expect(loaded(next, () => meOf())).rejects.toMatchObject({
			status: 307,
			location: home()
		});
	});

	it.each(ELSEWHERE)('nor will they be once they signed in (%s)', async (next) => {
		expect(await loaded(next, () => problem(401))).toEqual({
			next: home(),
			error: null,
			oidc: 'Muster ID'
		});
	});
});

describe('sign-in page', () => {
	it('signs in and returns to the page the user came from', async () => {
		serve(signedIn);
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });
		// The language and the look at the top are the page's banner.
		expect(screen.getByRole('banner')).toBeTruthy();

		await enterPassword();

		expect(await sentTo(fetchMock, LOGIN)).toMatchObject({
			username: 'john',
			password: 'secret',
			code: null
		});
		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
		expect(session.user?.username).toBe('john');
		expect(session.csrfToken).toBe('token');
		expect((screen.getByLabelText(m.login_password()) as HTMLInputElement).value).toBe('');
	});

	it('starts the app afresh when another user signs in than this tab knew before', async () => {
		// Someone was signed in here; their session ended, the page was never reloaded.
		session.start(sessionOf({ id: 'the-one-before' }));
		session.clear();
		const replace = vi.fn();
		vi.stubGlobal('location', { ...window.location, replace });
		serve(signedIn);
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });

		await enterPassword();

		// A full load.
		expect(replace).toHaveBeenCalledWith('/ui/inbox');
		expect(goto).not.toHaveBeenCalled();
	});

	it('goes on within the app when the same user signs in again', async () => {
		session.start(signedIn());
		session.clear();
		const replace = vi.fn();
		vi.stubGlobal('location', { ...window.location, replace });
		serve(signedIn);
		render(Page, { data: { next: '/ui/inbox', oidc: null, error: null } });

		await enterPassword();

		expect(goto).toHaveBeenCalledWith('/ui/inbox', { replace: true });
		expect(replace).not.toHaveBeenCalled();
	});

	it('says when the password is wrong', async () => {
		serve(refused);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain(m.login_failed());
		expect(screen.getByLabelText(m.login_password()).getAttribute('aria-describedby')).toBe(
			'login-error'
		);
		expect(goto).not.toHaveBeenCalled();
	});

	it('asks for the second factor, then signs in with the code', async () => {
		serve(secondFactor, signedIn);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		const code = await screen.findByLabelText(m.login_totp_label());
		expect(document.activeElement).toBe(code);
		await user.type(code, '123 456');
		await user.click(screen.getByRole('button', { name: m.login_submit() }));

		expect(await sentTo(fetchMock, LOGIN)).toMatchObject({
			username: 'john',
			password: 'secret',
			code: '123456',
			recovery_code: null
		});
		expect(goto).toHaveBeenCalledWith('/ui/', { replace: true });
	});

	it('takes a recovery code instead', async () => {
		serve(secondFactor, refused);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		await user.click(await screen.findByRole('button', { name: m.login_use_recovery() }));
		await user.type(screen.getByLabelText(m.login_recovery_label()), ' abcd-efgh ');
		await user.click(screen.getByRole('button', { name: m.login_submit() }));

		expect(await sentTo(fetchMock, LOGIN)).toMatchObject({
			code: null,
			recovery_code: 'abcd-efgh'
		});
		expect((await screen.findByRole('alert')).textContent).toContain(m.login_code_failed());
	});

	it('goes back to the name of the user, for another one', async () => {
		serve(secondFactor);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		const user = await enterPassword();
		await user.click(await screen.findByRole('button', { name: m.login_back() }));

		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByLabelText(m.login_username()))
		);
		expect(screen.getByLabelText<HTMLInputElement>(m.login_username()).value).toBe('john');
	});

	it('says why no code can be checked, and still takes a recovery code', async () => {
		serve(secondFactor, () => problem(409, { code: 'totp_secret_unreadable' }));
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
		serve(() =>
			problem(429, { detail: 'too many failed attempts; try again later' }, { 'retry-after': '30' })
		);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain(
			m.error_too_many({ count: 30 })
		);
	});

	it('says that the server cannot be reached', async () => {
		serve(offline);
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain(m.error_network());
	});

	it('shows the detail of other refusals', async () => {
		serve(() => problem(500, { detail: 'database: down' }));
		render(Page, { data: { next: '/ui/', oidc: null, error: null } });

		await enterPassword();

		expect((await screen.findByRole('alert')).textContent).toContain('database: down');
	});

	it('offers the identity provider only when one is configured', () => {
		const { unmount } = render(Page, { data: { next: '/ui/', oidc: null, error: null } });
		// None at all: with nothing configured it would bear no name either.
		expect(screen.queryByRole('link')).toBeNull();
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
