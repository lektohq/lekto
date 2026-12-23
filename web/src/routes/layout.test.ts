// What the app does once its session is gone.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { home, loginHref } from '#lib/navigation.ts';
import { recheckSession, session } from '#lib/session.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { knowRef } from '#lib/testing/refs.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import './+layout.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const IBAN = 'DE89 3704 0044 0532 0130 00';
const assign = vi.fn();

beforeEach(async () => {
	assign.mockReset();
	vi.stubGlobal('location', { pathname: '/ui/documents', search: '?tag=t1', assign });
	signIn();
	await knowRef('iban', 'r1', IBAN);
	expect(refValue('iban', 'r1')).toBe(IBAN);
});

afterEach(() => session.clear());

/** The server says who is signed in; the values of the filters are asked for and stay open. */
function answers(me: () => unknown) {
	vi.stubGlobal(
		'fetch',
		fakeApi({ 'GET /api/v1/auth/me': me }, () => new Promise<Response>(() => {}))
	);
}

it('forgets what the filters name and asks to sign in when the session has expired', async () => {
	answers(() => problem(401));
	await recheckSession();
	expect(goto).toHaveBeenCalledWith(loginHref('/ui/documents?tag=t1'), { replace: true });
	expect(refValue('iban', 'r1')).toBeUndefined();
});

it('forgets it and starts anew when someone else signed in in another tab', async () => {
	answers(() => meOf({ user: { id: 'u2', username: 'jane', role: 'user', active: true } }));
	await recheckSession();
	expect(assign).toHaveBeenCalledWith(home());
	expect(refValue('iban', 'r1')).toBeUndefined();
});
