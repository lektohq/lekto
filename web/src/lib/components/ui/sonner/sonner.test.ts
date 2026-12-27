import { render, screen, waitFor } from '@testing-library/svelte';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { TOAST_ACTION_CLASS } from '#lib/toasts.ts';
import Toaster from './sonner.svelte';

afterEach(() => toast.dismiss());

describe('the toaster', () => {
	it('names its region and the ✕ of a toast in the language of the UI', async () => {
		render(Toaster, { closeButton: true });
		toast.info('Gespeichert.');
		await waitFor(() => expect(document.querySelector('[data-sonner-toast]')).not.toBeNull());
		const region = document.querySelector('section[aria-label]');
		expect(region?.getAttribute('aria-label')?.startsWith(m.toast_region())).toBe(true);
		expect(
			document.querySelector('[data-sonner-toast] [data-close-button]')?.getAttribute('aria-label')
		).toBe(m.toast_close());
	});

	it('gives the button of a toast a hit area, a finger wide on a phone', async () => {
		render(Toaster);
		toast.info('Gespeichert.', { action: { label: 'Rückgängig', onClick: () => undefined } });
		const action = await screen.findByRole('button', { name: 'Rückgängig' });
		expect(TOAST_ACTION_CLASS.split(' ')).toContain('max-sm:hit-area');
		expect(action.className).toContain(TOAST_ACTION_CLASS);
	});
});
