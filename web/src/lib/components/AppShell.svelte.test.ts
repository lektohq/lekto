import { cleanup, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet, flushSync, tick } from 'svelte';
import { afterEach, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { SHARED_CACHE } from '#lib/app-cache.ts';
import { conditionsOfRef } from '#lib/filter-conditions.svelte.ts';
import { NO_FILTERS } from '#lib/filters.ts';
import { rememberFilters, rememberedFilters } from '#lib/listing.ts';
import { leaveDevice } from '#lib/push-device.ts';
import { openMenu, takeFromMenu } from '#lib/testing/layers.ts';
import { knowConditions, knowRef } from '#lib/testing/refs.ts';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { keepShare } from '#lib/shared-files.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { signIn } from '#lib/testing/session.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { settled } from '#lib/testing/time.ts';
import AppShell from './AppShell.svelte';
import UnsavedGuard from './UnsavedGuard.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('#lib/push-device.ts', async (original) => ({
	...(await original<typeof import('#lib/push-device.ts')>()),
	leaveDevice: vi.fn(async () => {})
}));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const children = createRawSnippet(() => ({ render: () => '<p>content</p>' }));
const EMPTY = { all: [], not: false };
const IBAN = 'DE89 3704 0044 0532 0130 00';

afterEach(async () => {
	session.clear();
	phone.override(null);
	await tick();
	vi.mocked(goto).mockReset();
});

/** Signs out in the account menu of the shell. */
const signOut = () =>
	takeFromMenu(
		screen.getByRole('button', { name: m.account_menu({ username: 'john' }) }),
		m.sign_out()
	);

// The documents page stands while the shell signs out and reads the conditions and the facts'
// values of its filters (chips, `lensReady`): what the shell forgets makes it ask again, and the
// API still answers until the session ends. The page goes only when the sign-in page has taken
// its place, a moment after the shell set off there. Gives the number of the page's questions
// the API got once the session had ended.
async function signOutWhile(reading: boolean): Promise<number> {
	phone.override(false);
	signIn('user');
	let signedOut = false;
	let askedSignedOut = 0;
	const answer =
		<T>(body: T) =>
		() => {
			if (!signedOut) return body;
			askedSignedOut += 1;
			return problem(401);
		};
	vi.stubGlobal(
		'fetch',
		fakeApi({
			'GET /api/v1/documents/conditions/ref-1': answer({ ref: 'ref-1', conditions: EMPTY }),
			'GET /api/v1/identifiers/refs/iban/ref-2': answer({ kind: 'iban', ref: 'ref-2', value: IBAN })
		})
	);
	await knowConditions('ref-1', EMPTY);
	await knowRef('iban', 'ref-2', IBAN);
	const stands = $effect.root(() => {
		$effect(() => {
			if (!reading) return;
			conditionsOfRef('ref-1');
			refValue('iban', 'ref-2');
		});
	});
	let gone = false;
	const leave = () => {
		if (gone) return;
		gone = true;
		stands();
	};
	vi.mocked(goto).mockImplementation(
		() =>
			new Promise<void>((resolve) =>
				setTimeout(() => {
					leave();
					resolve();
				})
			)
	);
	flushSync();
	// The sign-out takes a round trip, as in the browser.
	let loggedOut: () => void = () => {};
	const logout = vi.spyOn(session, 'logout').mockImplementation(
		() =>
			new Promise<void>((resolve) => {
				loggedOut = () => {
					signedOut = true;
					resolve();
				};
			})
	);
	render(AppShell, { children });

	await signOut();
	await vi.waitFor(() => expect(logout).toHaveBeenCalled());
	// The page asks again while the session holds, and the answers come.
	await settled();
	loggedOut();
	await vi.waitFor(() => expect(gone).toBe(true));
	await settled();
	leave();
	return askedSignedOut;
}

it('keeps nothing of the filters after signing out while the documents page still reads them', async () => {
	await signOutWhile(true);
	// An answer kept would be the conditions and the value.
	expect(conditionsOfRef('ref-1') ?? null).toBeNull();
	expect(refValue('iban', 'ref-2') ?? null).toBeNull();
});

it('asks the API nothing once signed out while the documents page still reads its filters', async () => {
	// Its refusal would lead to the sign-in page with the way back to the filtered documents,
	// for the next person.
	expect(await signOutWhile(true)).toBe(0);
});

it('forgets them on signing out when no page reads them', async () => {
	await signOutWhile(false);
	expect(conditionsOfRef('ref-1')).toBeUndefined();
	expect(refValue('iban', 'ref-2')).toBeUndefined();
});

it('forgets the remembered filters on signing out: nothing of them stays on the device', async () => {
	phone.override(false);
	signIn('user');
	const id = session.user!.id;
	rememberFilters({ ...NO_FILTERS, contacts: ['c1'] }, id);
	const logout = vi.spyOn(session, 'logout').mockResolvedValue();
	render(AppShell, { children });

	await signOut();

	await vi.waitFor(() => expect(logout).toHaveBeenCalled());
	expect(rememberedFilters(id)).toBeNull();
	expect(localStorage.getItem('lekto.documents.filters')).toBeNull();
});

it('gives the device up before the session ends: no more notifications of this person', async () => {
	phone.override(false);
	signIn('user');
	const order: string[] = [];
	vi.mocked(leaveDevice).mockImplementation(async () => void order.push('device'));
	vi.spyOn(session, 'logout').mockImplementation(async () => void order.push('session'));
	render(AppShell, { children });

	await signOut();

	// The device first, then the session.
	await vi.waitFor(() => expect(order).toEqual(['device', 'session']));
});

it('leaves none of the files shared with the app on the device', async () => {
	phone.override(false);
	signIn('user');
	const device = fakeCaches();
	await keepShare(crypto.randomUUID(), [new File(['x'], 'Befund.pdf')]);
	const logout = vi.spyOn(session, 'logout').mockRejectedValueOnce(new Error('offline'));
	render(AppShell, { children });

	// Not signed out: they stay for who is still signed in.
	await signOut();
	await vi.waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
	await settled();
	expect(await device.keys()).toEqual([SHARED_CACHE]);

	logout.mockResolvedValue();
	await signOut();
	await vi.waitFor(() => expect(goto).toHaveBeenCalled());
	expect(await device.keys()).toEqual([]);
});

it('asks before it signs out over what is unsaved: the session holds where one stays', async () => {
	phone.override(false);
	signIn('user');
	vi.mocked(leaveDevice).mockClear();
	const logout = vi.spyOn(session, 'logout').mockResolvedValue();
	render(AppShell, { children });
	render(UnsavedGuard, { dirty: true });
	const answer = async (name: string) =>
		userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name }));

	await signOut();
	await answer(m.cancel());
	expect(leaveDevice).not.toHaveBeenCalled();
	expect(logout).not.toHaveBeenCalled();
	expect(goto).not.toHaveBeenCalled();

	await signOut();
	await answer(m.unsaved_discard());
	await vi.waitFor(() => expect(goto).toHaveBeenCalled());
	expect(logout).toHaveBeenCalledTimes(1);
});

/** The switch of "All users" in the account's menu, or on a phone in the sheet; null where the
 * caller gets none. */
async function allUsersSwitch(onPhone: boolean) {
	phone.override(onPhone);
	render(AppShell, { children });
	if (!onPhone) {
		const name = m.account_menu({ username: 'john' });
		const menu = await openMenu(screen.getByRole('button', { name }));
		expect(within(menu).getByRole('menuitem', { name: m.sign_out() })).toBeTruthy();
		return within(menu).queryByRole('menuitemcheckbox', { name: new RegExp(m.all_users()) });
	}
	await userEvent.click(screen.getByRole('button', { name: m.nav_open() }));
	const sheet = await screen.findByRole('dialog');
	expect(within(sheet).getByRole('button', { name: m.sign_out() })).toBeTruthy();
	return within(sheet).queryByRole('switch', { name: new RegExp(m.all_users()) });
}

it.each([
	['in the account menu', false],
	['in the sheet of a phone', true]
])('offers an admin, and nobody else, to see all users %s', async (_, onPhone) => {
	signIn('user');
	expect(await allUsersSwitch(onPhone)).toBeNull();
	cleanup();
	signIn('admin');
	expect(await allUsersSwitch(onPhone)).toBeTruthy();
});

it('shows the first character of the name of the account, an emoji as one', () => {
	phone.override(false);
	signIn('user', { username: '🧾john' });
	render(AppShell, { children });
	const account = screen.getByRole('button', { name: m.account_menu({ username: '🧾john' }) });
	expect(account.textContent?.trim()).toBe('🧾');
});

it('says "Offline" while there is no connection', async () => {
	signIn('user');
	const connected = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true);
	render(AppShell, { children });
	expect(screen.queryByText(m.offline())).toBeNull();
	connected.mockReturnValue(false);
	window.dispatchEvent(new Event('offline'));
	expect((await screen.findByText(m.offline())).getAttribute('role')).toBe('status');
	connected.mockReturnValue(true);
	window.dispatchEvent(new Event('online'));
	await vi.waitFor(() => expect(screen.queryByText(m.offline())).toBeNull());
});

it('marks the inbox as the current area for a document opened from there', () => {
	signIn('user');
	goTo('/ui/documents/d1?from=inbox');
	render(AppShell, { children });
	const nav = screen.getByRole('navigation', { name: m.nav_main() });
	const link = (name: string) => within(nav).getByRole('link', { name });
	expect(link(m.nav_inbox()).getAttribute('aria-current')).toBe('page');
	expect(link(m.nav_documents()).getAttribute('aria-current')).toBeNull();
});
