import { fireEvent, render, screen } from '@testing-library/svelte';
import { createRawSnippet, flushSync, tick } from 'svelte';
import { afterEach, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { conditionsOfRef } from '#lib/filter-conditions.svelte.ts';
import { knowConditions, knowRef } from '#lib/testing/refs.ts';
import { refValue } from '#lib/fact-refs.svelte.ts';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import AppShell from './AppShell.svelte';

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
	vi.restoreAllMocks();
	vi.mocked(goto).mockReset();
});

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

	await fireEvent.pointerDown(
		screen.getByRole('button', { name: m.account_menu({ username: 'john' }) }),
		{ button: 0, pointerType: 'mouse' }
	);
	const menu = await screen.findByRole('menu');
	await fireEvent.click(
		[...menu.querySelectorAll('[role="menuitem"]')].find(
			(item) => item.textContent?.trim() === m.sign_out()
		)!
	);
	await vi.waitFor(() => expect(logout).toHaveBeenCalled());
	// The page asks again while the session holds, and the answers come.
	await new Promise((resolve) => setTimeout(resolve, 0));
	loggedOut();
	await vi.waitFor(() => expect(gone).toBe(true));
	await new Promise((resolve) => setTimeout(resolve, 0));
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
