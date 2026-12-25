// The frame of the signed-in app: what it asks when it starts.
import { fireEvent, render } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, masterData } from '#lib/testing/api.ts';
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
			() => ({})
		);
		vi.stubGlobal('fetch', api);
		fakeTime(); // a refresh the counter puts off would fall due: it passes at once
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		await elapse(5000);
		expect(calls(api).filter((call) => call === 'GET /api/v1/inbox/summary')).toHaveLength(1);
	});

	it('asks who is signed in as the browser brings its page back as it was left', async () => {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const api = fakeApi(
			{
				...masterData(),
				'GET /api/v1/inbox/summary': () => summaryOf(),
				'GET /api/v1/auth/me': () => meOf()
			},
			() => ({})
		);
		vi.stubGlobal('fetch', api);
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		const asked = () => calls(api).filter((call) => call === 'GET /api/v1/auth/me').length;
		await fireEvent(window, new PageTransitionEvent('pageshow', { persisted: false }));
		await settled(api);
		expect(asked()).toBe(0);
		await fireEvent(window, new PageTransitionEvent('pageshow', { persisted: true }));
		await vi.waitFor(() => expect(asked()).toBe(1));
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
		await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalledTimes(3));
		expect(done).toBe(false);
		answer({ time: '07:00', time_zone: 'America/New_York' });
		await loading;
		expect(serverDay.zone).toBe('America/New_York');
	});
});
