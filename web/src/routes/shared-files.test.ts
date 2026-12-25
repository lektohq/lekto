// What the app's root does with files shared with it: they stay for an hour, and for one person.
import { fireEvent, render } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SHARED_CACHE, SHARED_FOR_MS, sharedKey } from '#lib/app-cache.ts';
import { BASE } from '#lib/base.ts';
import { session } from '#lib/session.svelte.ts';
import { keepShare, waitingShares } from '#lib/shared-files.ts';
import { fakeCaches, type FakeCaches } from '#lib/testing/caches.ts';
import { signIn } from '#lib/testing/session.ts';
import { fixedDate } from '#lib/testing/time.ts';
import Layout from './+layout.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const ID = '0b0e7c1e-2f2a-4d67-9a43-6f1f0c2d9e11';
const START = Date.parse('2026-03-02T10:00:00Z');

let device: FakeCaches;
const kept = () => device.paths(SHARED_CACHE).includes(sharedKey(BASE, ID, 0));
const start = () =>
	render(Layout, { children: createRawSnippet(() => ({ render: () => '<p>Seite</p>' })) });

beforeEach(async () => {
	device = fakeCaches();
	fixedDate(new Date(START));
	await keepShare(ID, [new File(['x'], 'eins.pdf', { type: 'application/pdf' })]);
});
afterEach(() => session.clear());

it('removes a share past its hour as it starts, also on the sign-in page', async () => {
	vi.setSystemTime(START + SHARED_FOR_MS + 1);
	start();
	await vi.waitFor(() => expect(kept()).toBe(false));
});

it('removes a share past its hour as it comes to the front again', async () => {
	start();
	await vi.waitFor(async () => expect(await waitingShares('u1')).toHaveLength(1));
	vi.setSystemTime(START + SHARED_FOR_MS + 1);
	expect(kept()).toBe(true);
	await fireEvent(document, new Event('visibilitychange'));
	await vi.waitFor(() => expect(kept()).toBe(false));
});

it('removes a share of someone else as soon as another person signs in', async () => {
	await waitingShares('u1');
	start();
	signIn('user', { id: 'u1' });
	await vi.waitFor(async () => expect(await waitingShares('u1')).toHaveLength(1));
	signIn('user', { id: 'u2' });
	await vi.waitFor(() => expect(kept()).toBe(false));
});
