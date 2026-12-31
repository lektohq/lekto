// The upload dialog: what it takes, and what it offers to share files with Lekto from a device.
// Its uploads into the personal space: the test of the inbox.
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held } from '#lib/testing/api.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import { signIn } from '#lib/testing/session.ts';
import { settled } from '#lib/testing/time.ts';
import { tokenOf } from '#lib/testing/users.ts';
import { uploads } from '#lib/upload.svelte.ts';
import UploadDialog from './UploadDialog.svelte';

const install = () => screen.queryByRole('button', { name: m.upload_install_app() });
const shortcut = () => screen.queryByRole('link', { name: m.upload_set_up_shortcut() });

beforeEach(() => signIn('user'));
afterEach(() => {
	uploads.reset();
	session.clear();
});

describe('UploadDialog', () => {
	it('stays open after a drop without files', async () => {
		render(UploadDialog, { open: true });
		await fireEvent.drop(screen.getByText(m.upload_drop()), {
			dataTransfer: { types: ['text/plain'], items: [], files: [] }
		});
		await settled();
		expect(screen.getByRole('dialog').dataset.state).toBe('open');
		expect(uploads.items).toEqual([]);
	});

	it('offers to install the app on Android alone, where files can be shared with it', () => {
		window.dispatchEvent(new Event('beforeinstallprompt', { cancelable: true }));
		try {
			deviceOf('Mozilla/5.0 (X11; Linux x86_64) Chrome/140.0.0.0');
			const { unmount } = render(UploadDialog, { open: true });
			expect(screen.getByRole('dialog')).toBeTruthy();
			expect(install()).toBeNull();
			unmount();
			deviceOf('Mozilla/5.0 (Linux; Android 16) Chrome/140.0.0.0 Mobile', 5);
			render(UploadDialog, { open: true });
			expect(install()).toBeTruthy();
		} finally {
			window.dispatchEvent(new Event('appinstalled'));
		}
	});

	it('offers the shortcut on an iPhone once it is known that none is set up', async () => {
		deviceOf('Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)', 5);
		session.shortcutUrl = 'https://shortcuts.example.test/lekto';
		const tokens = held();
		vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/auth/tokens': tokens.route }));
		render(UploadDialog, { open: true });
		await waitFor(() => expect(tokens.asked).toBe(1));
		expect(shortcut()).toBeNull();
		tokens.answer([tokenOf('read')]);
		await waitFor(() => expect(shortcut()).toBeTruthy());
	});
});
