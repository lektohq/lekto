// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { render } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { session } from '#lib/session.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { uploadDialog } from '#lib/upload-dialog.svelte.ts';
import GlobalShortcuts from './GlobalShortcuts.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

afterEach(() => {
	uploadDialog.open = false;
	vi.mocked(goto).mockReset();
	session.clear();
});

/** Presses U on the page. */
function upload() {
	document.body.dispatchEvent(
		new KeyboardEvent('keydown', { key: 'u', bubbles: true, cancelable: true })
	);
}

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
