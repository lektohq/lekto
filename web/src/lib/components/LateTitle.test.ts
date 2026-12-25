import { render } from '@testing-library/svelte';
import { beforeEach, expect, it, vi } from 'vitest';
import { arrive } from '#lib/testing/leaving.ts';
import { settled } from '#lib/testing/time.ts';
import LateTitle from './LateTitle.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

beforeEach(() => {
	document.title = '';
	render(LateTitle);
});

/** The title of the page is `title` from now on. */
async function titled(title: string) {
	document.title = title;
	await settled();
}

/** A navigation ends on a page with this title. */
async function arriveAt(title: string) {
	await titled(title);
	arrive();
	await settled();
}

const said = () => document.querySelector('[aria-live="polite"]')!.textContent;

it('says the title of a page once the name of what it shows is loaded', async () => {
	await arriveAt('Rule · Lekto DMS');
	expect(said()).toBe('');
	await titled('Rent · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});

it('says nothing of a title that stood as one came, nor of a name that is changed later', async () => {
	await arriveAt('Inbox · Lekto DMS');
	expect(said()).toBe('');
	await arriveAt('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	await titled('Rent of the flat · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});

it('says the same name again where one comes back to it', async () => {
	await arriveAt('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	await arriveAt('Rules · Lekto DMS');
	expect(said()).toBe('');
	await arriveAt('Rule · Lekto DMS');
	await titled('Rent · Lekto DMS');
	expect(said()).toBe('Rent · Lekto DMS');
});
