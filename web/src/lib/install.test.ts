import { describe, expect, it, vi } from 'vitest';
import { install } from '#lib/install.svelte.ts';

/** The browser offers to install the app. */
function offered() {
	const offer = Object.assign(new Event('beforeinstallprompt', { cancelable: true }), {
		prompt: vi.fn(async () => {}),
		userChoice: Promise.resolve({ outcome: 'dismissed' as const })
	});
	window.dispatchEvent(offer);
	return offer;
}

describe('installing the app', () => {
	it('hears the browser’s offer from the start, before any page asks', () => {
		const offer = offered();
		expect(offer.defaultPrevented).toBe(true);
		expect(install.available).toBe(true);
		window.dispatchEvent(new Event('appinstalled'));
		expect(install.available).toBe(false);
	});

	it('shows the browser’s dialog once for each offer', async () => {
		const offer = offered();
		await install.ask();
		expect(offer.prompt).toHaveBeenCalledOnce();
		expect(install.available).toBe(false);
		await install.ask();
		expect(offer.prompt).toHaveBeenCalledOnce();
		offered();
		expect(install.available).toBe(true);
		window.dispatchEvent(new Event('appinstalled'));
	});
});
