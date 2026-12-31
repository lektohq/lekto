// What the app does as it starts, and once its session is gone.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, expect, it, onTestFinished, vi } from 'vitest';
import { createRawSnippet, tick } from 'svelte';
import { goto } from '$app/navigation';
import { startAppUpdates } from '#lib/app-update.ts';
import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { home, loginHref } from '#lib/navigation.ts';
import { getLocale, setLocale } from '#lib/paraglide/runtime.js';
import { recheckSession, session } from '#lib/session.svelte.ts';
import { fakeApi, problem, noAnswer } from '#lib/testing/api.ts';
import { entryNumber, openPage, pressBack } from '#lib/testing/back.ts';
import { left } from '#lib/testing/layers.ts';
import { leave } from '#lib/testing/leaving.ts';
import { knowRef } from '#lib/testing/refs.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import Root from './+layout.svelte';
import './+layout.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('#lib/app-update.ts', () => ({ startAppUpdates: vi.fn() }));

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
	answers(() => meOf({ user: { id: 'u2', username: 'jane' } }));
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
	answers(() => meOf({ user: { id: 'u2', username: 'jane' } }));
	await recheckSession();
	expect(held).toEqual([false, false]);
	expect(screen.queryByRole('alertdialog')).toBeNull();
});

it('watches for new versions and goes where a tapped notification leads', async () => {
	session.clear();
	vi.stubGlobal('location', { origin: 'http://lekto', pathname: '/ui/' });
	const container = new EventTarget();
	vi.stubGlobal('navigator', { ...navigator, serviceWorker: container });
	render(Root, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
	expect(startAppUpdates).toHaveBeenCalledOnce();
	const port = { postMessage: vi.fn() };
	const tap = new MessageEvent('message', { data: { type: 'open', url: '/ui/documents/d1' } });
	Object.defineProperty(tap, 'ports', { value: [port] });
	container.dispatchEvent(tap);
	await waitFor(() => expect(goto).toHaveBeenCalledWith('/ui/documents/d1'));
	expect(port.postMessage).toHaveBeenCalledWith({ taken: true });
});

it('names the language of its texts on the page, for a screen reader', async () => {
	const before = getLocale();
	onTestFinished(() => void setLocale(before, { reload: false }));
	void setLocale('de', { reload: false });
	render(Root, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
	await tick();
	expect(document.documentElement.lang).toBe('de');
});

it('has the back button close what is open over the entry shown, of a page or of a state of it', async () => {
	render(Root, { children: createRawSnippet(() => ({ render: () => '<p>Page</p>' })) });
	const question = () =>
		render(ConfirmDialog, {
			open: true,
			title: 'Delete it?',
			description: 'It is gone then.',
			confirmLabel: 'Delete',
			onconfirm: () => Promise.resolve()
		});
	const changes = [
		() => (testPage.url = new URL('http://lekto/ui/documents')),
		() => (testPage.state = { words: 'Strom' })
	];
	for (const change of changes) {
		openPage({ shows: change });
		const here = openPage({ shows: change });
		await tick();
		question();
		await screen.findByRole('alertdialog');
		await pressBack();
		await left('alertdialog');
		expect(entryNumber()).toBe(here);
	}
});
