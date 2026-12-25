// What the app does once its session is gone.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { home, loginHref } from '#lib/navigation.ts';
import { recheckSession, session } from '#lib/session.svelte.ts';
import { fakeApi, problem, noAnswer } from '#lib/testing/api.ts';
import { leave } from '#lib/testing/leaving.ts';
import { knowRef } from '#lib/testing/refs.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import './+layout.ts';

vi.mock('$app/navigation', () => import('#lib/testing/leaving.ts'));

const IBAN = 'DE89 3704 0044 0532 0130 00';
const replace = vi.fn();

beforeEach(async () => {
	replace.mockReset();
	vi.stubGlobal('location', { pathname: '/ui/documents', search: '?tag=t1', replace });
	signIn();
	await knowRef('iban', 'r1', IBAN);
	expect(refValue('iban', 'r1')).toBe(IBAN);
});

afterEach(() => session.clear());

/** The server says who is signed in; the values of the filters are asked for and stay open. */
function answers(me: () => unknown) {
	vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/me': me }, noAnswer));
}

it('forgets what the filters name and asks to sign in when the session has expired', async () => {
	answers(() => problem(401));
	await recheckSession();
	expect(goto).toHaveBeenCalledWith(loginHref('/ui/documents?tag=t1'), { replace: true });
	expect(refValue('iban', 'r1')).toBeUndefined();
});

it('forgets it and starts anew, in place of its page, when someone else signed in in another tab', async () => {
	answers(() => meOf({ user: { id: 'u2', username: 'jane', role: 'user', active: true } }));
	await recheckSession();
	expect(replace).toHaveBeenCalledWith(home());
	expect(refValue('iban', 'r1')).toBeUndefined();
});

it('asks nobody about what is unsaved: without the session it cannot be saved', async () => {
	render(UnsavedGuard, { dirty: true });
	const held: boolean[] = [];
	vi.mocked(goto).mockImplementation(
		async (to) => void held.push(leave(new URL(to, 'http://lekto'), { type: 'goto' }))
	);
	replace.mockImplementation(() => void held.push(leave(null, { type: 'leave' })));
	answers(() => problem(401));
	await recheckSession();
	signIn();
	answers(() => meOf({ user: { id: 'u2', username: 'jane', role: 'user', active: true } }));
	await recheckSession();
	expect(held).toEqual([false, false]);
	expect(screen.queryByRole('alertdialog')).toBeNull();
});
