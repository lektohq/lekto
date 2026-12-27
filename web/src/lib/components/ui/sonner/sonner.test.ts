import { render, screen, waitFor } from '@testing-library/svelte';
import { resetMode, setMode } from 'mode-watcher';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { TOAST_ACTION_CLASS, TOAST_CLOSE_CLASS } from '#lib/toasts.ts';
import Toaster from './sonner.svelte';

afterEach(() => {
	toast.dismiss();
	resetMode();
});

describe('the toaster', () => {
	it('names its region and the ✕ of a toast in the language of the UI', async () => {
		render(Toaster, { closeButton: true });
		toast.info('Gespeichert.');
		await waitFor(() => expect(document.querySelector('[data-sonner-toast]')).not.toBeNull());
		const region = document.querySelector('section[aria-label]');
		expect(region?.getAttribute('aria-label')?.startsWith(m.toast_region())).toBe(true);
		const close = document.querySelector('[data-sonner-toast] [data-close-button]');
		expect(close?.getAttribute('aria-label')).toBe(m.toast_close());
		expect(close?.className).toContain(TOAST_CLOSE_CLASS);
	});

	it('is dark in the dark design', async () => {
		setMode('dark');
		render(Toaster);
		toast.info('Gespeichert.');
		await waitFor(() =>
			expect(
				document.querySelector('[data-sonner-toaster]')?.getAttribute('data-sonner-theme')
			).toBe('dark')
		);
	});

	it.each([
		['success', 'circle-check'],
		['error', 'octagon-x'],
		['warning', 'triangle-exclamation-point'],
		['info', 'info']
	] as const)(
		'tells a toast of the kind %s by its sign too, not by its colour alone',
		async (kind, sign) => {
			render(Toaster);
			toast[kind]('Gespeichert.');
			await waitFor(() => expect(document.querySelector('[data-sonner-toast]')).not.toBeNull());
			const icon = document.querySelector('[data-sonner-toast] [data-icon] svg');
			expect([...(icon?.classList ?? [])]).toContain(`lucide-${sign}`);
		}
	);

	it('gives both buttons of a toast a hit area, a finger wide on a phone', async () => {
		render(Toaster);
		const button = (label: string) => ({ label, onClick: () => undefined });
		toast.info('Gelöscht.', { action: button('Rückgängig'), cancel: button('Papierkorb') });
		expect(TOAST_ACTION_CLASS.split(' ')).toContain('max-sm:hit-area');
		for (const name of ['Rückgängig', 'Papierkorb']) {
			const shown = await screen.findByRole('button', { name });
			expect(shown.className).toContain(TOAST_ACTION_CLASS);
		}
	});
});
