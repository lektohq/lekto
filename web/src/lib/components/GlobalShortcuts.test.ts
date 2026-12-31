// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
import GlobalShortcuts from './GlobalShortcuts.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

afterEach(() => {
	uploadDialog.open = false;
	shortcutsDialog.open = false;
	vi.mocked(goto).mockReset();
	session.clear();
});

/** Presses U on the page. */
function upload() {
	document.body.dispatchEvent(
		new KeyboardEvent('keydown', { key: 'u', bubbles: true, cancelable: true })
	);
}

describe('the keys of every page', () => {
	it('show the shortcuts with ?', async () => {
		signIn('user');
		render(GlobalShortcuts);
		await userEvent.keyboard('?');
		expect(await screen.findByRole('dialog', { name: m.shortcuts_title() })).toBeTruthy();
	});

	it('go to an area with G and its letter', async () => {
		signIn('user');
		render(GlobalShortcuts);
		await userEvent.keyboard('gd');
		expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/documents');
	});
});

describe('U, the upload', () => {
	it('goes to the inbox with the wish in its history entry: the inbox opens "Hochladen"', () => {
		signIn('user');
		goTo('/ui/documents');
		render(GlobalShortcuts);
		upload();
		expect(goto).toHaveBeenCalledWith('/ui/inbox', {
			state: { upload: true, by: 'u1' },
			persistState: true
		});
		expect(uploadDialog.open).toBe(false);
	});

	it('leaves nothing open for later where the page keeps the user', async () => {
		signIn('user');
		goTo('/ui/documents/d1');
		// The page's guard cancels the way: the address stays.
		vi.mocked(goto).mockResolvedValue(undefined);
		render(GlobalShortcuts);
		upload();
		expect(goto).toHaveBeenCalledWith('/ui/inbox', expect.anything());
		// Once the way has ended.
		await vi.mocked(goto).mock.results[0].value;
		expect(uploadDialog.open).toBe(false);
	});

	it('opens it at once in the inbox', () => {
		signIn('user');
		goTo('/ui/inbox');
		render(GlobalShortcuts);
		upload();
		expect(goto).not.toHaveBeenCalled();
		expect(uploadDialog.open).toBe(true);
	});
});
