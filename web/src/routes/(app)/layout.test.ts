// The frame of the signed-in app: what it asks when it starts.
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { isNetworkError } from '#lib/errors.ts';
import { events } from '#lib/events.svelte.ts';
import { inbox } from '#lib/inbox.svelte.ts';
import { intakeOf } from '#lib/intake.ts';
import { loginHref } from '#lib/navigation.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import { skippedDialog } from '#lib/skipped-dialog.svelte.ts';
import { calls, fakeApi, held, masterData, noAnswer, offline, problem } from '#lib/testing/api.ts';
import { pushBrowser } from '#lib/testing/browser.ts';
import { fakeCaches } from '#lib/testing/caches.ts';
import { HERE, leave } from '#lib/testing/leaving.ts';
import { FakeEventSource, streamEvents } from '#lib/testing/events.ts';
import { summaryOf } from '#lib/testing/documents.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { meOf, signIn } from '#lib/testing/session.ts';
import { unsaved } from '#lib/unsaved.svelte.ts';
import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
import { uploads } from '#lib/upload.svelte.ts';
import Layout from './+layout.svelte';
import { load as loadPages } from './+layout.ts';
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

	it('keeps nothing of who signed out: no stream, no number, no upload', async () => {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		vi.stubGlobal(
			'fetch',
			fakeApi(
				{ ...masterData(), 'GET /api/v1/inbox/summary': () => summaryOf({ open: 3 }) },
				noAnswer
			)
		);
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		await waitFor(() => expect(inbox.open).toBe(3));
		uploads.add(intakeOf([new File(['x'], 'vertrag.pdf')]));
		const stream = FakeEventSource.last;
		expect(uploads.items).toHaveLength(1);
		expect(stream.closed).toBe(false);
		session.clear();
		await waitFor(() => expect(stream.closed).toBe(true));
		expect(inbox.summary).toBeNull();
		expect(uploads.items).toEqual([]);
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

describe('the app frame after someone left for a page elsewhere, asked nothing', () => {
	const event = (persisted: boolean) => new PageTransitionEvent('pageshow', { persisted });

	it.each([
		['the browser shows it as it was left', () => fireEvent(window, event(true))],
		['it is in sight again', () => fireEvent(document, new Event('visibilitychange'))]
	])('asks about what is unsaved again once %s', async (_, shown) => {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const routes = {
			...masterData(),
			'GET /api/v1/inbox/summary': () => summaryOf(),
			'GET /api/v1/auth/me': () => meOf()
		};
		vi.stubGlobal('fetch', fakeApi(routes, noAnswer));
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
		onTestFinished(() => unsaved.arrived());
		await unsaved.pass(() => {});
		expect(unsaved.leaving).toBe(true);
		await shown();
		expect(unsaved.leaving).toBe(false);
	});
});

// Before the modules are loaded anew below: what is loaded on demand is of this one app.
describe('what stands over the page without being part of it', () => {
	function start() {
		streamEvents();
		signIn('user', { id: 'u1', username: 'jane' });
		goTo('/ui/inbox');
		const summary = { 'GET /api/v1/inbox/summary': () => summaryOf() };
		vi.stubGlobal('fetch', fakeApi({ ...masterData(), ...summary }, noAnswer));
		render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });
	}

	it('shows what an action skipped, whatever page stands', async () => {
		start();
		const reason = { code: 'in_trash', params: { id: 'd1' } } as const;
		const names = { titles: { d1: 'Strom' }, lookup: null };
		skippedDialog.show([{ document_id: 'd1', reason }], names);
		const dialog = await screen.findByRole('dialog', { name: m.bulk_details_title() });
		expect(dialog.textContent).toContain('Strom');
	});

	it('closes with the page, not with a change of its own address', async () => {
		start();
		const open = () => {
			shortcutsDialog.open = uploadDialog.open = true;
			skippedDialog.show([], { titles: {}, lookup: null });
		};
		const stands = () => [shortcutsDialog.open, uploadDialog.open, skippedDialog.shown !== null];
		open();
		leave(new URL('?tab=review', HERE), { type: 'popstate', delta: 1 });
		expect(stands()).toEqual([true, true, true]);
		leave(new URL('/ui/documents', HERE), { type: 'popstate', delta: 1 });
		expect(stands()).toEqual([false, false, false]);
	});
});

describe('the load of the signed-in pages', () => {
	const load = (address: string) =>
		(loadPages as (event: { url: URL }) => Promise<void>)({ url: new URL(address) });

	it('leads who is not signed in to the sign-in, and from there back to the same address', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/me': () => problem(401) }));
		await expect(load('http://localhost/ui/documents?tag=t1')).rejects.toMatchObject({
			status: 307,
			location: loginHref('/ui/documents?tag=t1')
		});
	});

	it('shows the pages without a connection only to a user it knows', async () => {
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/me': offline }));
		await expect(load('http://localhost/ui/documents')).rejects.toSatisfy(isNetworkError);
		signIn('user');
		await expect(load('http://localhost/ui/documents')).resolves.toBeUndefined();
	});

	// Every other test has the server's time zone set (`tests/setup.ts`), so only this one notices
	// when the load stops loading it, or stops waiting for it.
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
