// The frame of the signed-in app: what it asks when it starts.
import { fireEvent, render, waitFor } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, masterData, noAnswer } from '#lib/testing/api.ts';
import { pushBrowser } from '#lib/testing/browser.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { summaryOf } from '#lib/testing/documents.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import Layout from './+layout.svelte';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	events.stop();
	inbox.stop();
	session.clear();
});

describe('the app frame', () => {
	it('counts the inbox once when it starts, not twice', async () => {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const api = fakeApi(
			{ ...masterData(), 'GET /api/v1/inbox/summary': () => summaryOf() },
			noAnswer
		);
		vi.stubGlobal('fetch', api);
		fakeTime(); // a refresh the counter puts off would fall due: it passes at once
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		await elapse(5000);
		expect(calls(api).filter((call) => call === 'GET /api/v1/inbox/summary')).toHaveLength(1);
	});

	it('ends the notifications of someone else who never signed out here', async () => {
		streamEvents();
		fakeCaches();
		const { subscription } = pushBrowser('https://push.example/theirs');
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const api = fakeApi(
			{
				...masterData(),
				'GET /api/v1/inbox/summary': () => summaryOf(),
				'GET /api/v1/push/devices': () => []
			},
			noAnswer
		);
		vi.stubGlobal('fetch', api);
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		await waitFor(() => expect(subscription!.unsubscribe).toHaveBeenCalledOnce());
	});

	it('asks who is signed in as its page comes back to the front, or back as it was left', async () => {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const api = fakeApi(
			{
				...masterData(),
				'GET /api/v1/inbox/summary': () => summaryOf(),
				'GET /api/v1/auth/me': () => meOf()
			},
			noAnswer
		);
		vi.stubGlobal('fetch', api);
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		const asked = () => calls(api).filter((call) => call === 'GET /api/v1/auth/me').length;
		await fireEvent(window, new PageTransitionEvent('pageshow', { persisted: false }));
		await settled(api);
		expect(asked()).toBe(0);
		await fireEvent(window, new PageTransitionEvent('pageshow', { persisted: true }));
		await waitFor(() => expect(asked()).toBe(1));

		const state = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
		await fireEvent(document, new Event('visibilitychange'));
		await settled(api);
		expect(asked()).toBe(1);
		state.mockReturnValue('visible');
		await fireEvent(document, new Event('visibilitychange'));
		await waitFor(() => expect(asked()).toBe(2));
	});
});

// Every other test has the server's time zone set (`tests/setup.ts`), so only this one notices
// when the load of the signed-in pages stops loading it, or stops waiting for it.
describe('the load of the signed-in pages', () => {
	it('loads the server’s time zone with the user, before the page shows', async () => {
		vi.resetModules();
		let answer: (value: unknown) => void = () => {};
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/auth/me': () => meOf(),
				'GET /api/v1/fact-kinds': () => [],
				'GET /api/v1/rules/dates': () =>
					new Promise((resolve) => {
						answer = resolve;
					})
			})
		);
		const { serverDay } = await import('#lib/server-day.svelte.ts');
		const { load } = await import('./+layout.ts');
		let done = false;
		const loading = (load as (event: { url: URL }) => Promise<void>)({
			url: new URL('http://localhost/ui/documents')
		}).then(() => (done = true));
		await waitFor(() => expect(globalThis.fetch).toHaveBeenCalledTimes(3));
		expect(done).toBe(false);
		answer({ time: '07:00', time_zone: 'America/New_York' });
		await loading;
		expect(serverDay.zone).toBe('America/New_York');
	});
});

describe('the number on the app’s icon', () => {
	it.each([3, 0])(
		'stays as it is until the inbox is read, then is what it holds: %i',
		async (own) => {
			const icon = { setAppBadge: vi.fn(async () => {}), clearAppBadge: vi.fn(async () => {}) };
			Object.assign(navigator, icon);
			onTestFinished(() => {
				for (const key of Object.keys(icon)) Reflect.deleteProperty(navigator, key);
			});
			streamEvents();
			signIn('user', { id: 'u1', username: 'jane' });
			goTo('/ui/inbox');
			const summary = held();
			vi.stubGlobal(
				'fetch',
				fakeApi({ ...masterData(), 'GET /api/v1/inbox/summary': summary.route }, noAnswer)
			);
			render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
			await waitFor(() => expect(summary.asked).toBe(1));
			expect(icon.setAppBadge).not.toHaveBeenCalled();
			expect(icon.clearAppBadge).not.toHaveBeenCalled();
			summary.answer(summaryOf({ new: own }));
			await waitFor(() => expect(inbox.own).toBe(own));
			expect(icon.setAppBadge.mock.calls).toEqual(own > 0 ? [[own]] : []);
			expect(icon.clearAppBadge).toHaveBeenCalledTimes(own > 0 ? 0 : 1);
		}
	);
});
