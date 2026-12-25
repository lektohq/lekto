import { render } from '@testing-library/svelte';
import { beforeEach, expect, it, vi } from 'vitest';
import { afterNavigate } from '$app/navigation';
import { settled } from '#lib/testing/time.ts';
import LateTitle from './LateTitle.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

beforeEach(() => {
	document.title = '';
	vi.mocked(afterNavigate).mockClear();
	render(LateTitle);
});

/** The title of the page is `title` from now on. */
async function titled(title: string) {
	document.title = title;
	await settled();
}

/** A navigation ends on a page with this title. */
async function arrive(title: string) {
	await titled(title);
	for (const [arrived] of vi.mocked(afterNavigate).mock.calls) {
		arrived({} as Parameters<typeof arrived>[0]);
	}
	await settled();
}

const said = () => document.querySelector('[aria-live="polite"]')!.textContent;

it('says the title of a page once the name of what it shows is loaded', async () => {
	await arrive('Rule · Lekto DMS');
	expect(said()).toBe('');
	await titled('Rent · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});

it('says nothing of a title that stood as one came, nor of a name that is changed later', async () => {
	await arrive('Inbox · Lekto DMS');
	expect(said()).toBe('');
	await arrive('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	await titled('Rent of the flat · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});

it('says the same name again where one comes back to it', async () => {
	await arrive('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	await arrive('Rules · Lekto DMS');
	expect(said()).toBe('');
	await arrive('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});
