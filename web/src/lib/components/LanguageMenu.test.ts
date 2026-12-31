import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { getLocale, LANGUAGE_NAMES, locales } from '#lib/i18n.ts';
import { takeFromMenu } from '#lib/testing/layers.ts';
import LanguageMenu from './LanguageMenu.svelte';

describe('the language menu of the sign-in', () => {
	it('is named by what it shows, then by what it is', () => {
		render(LanguageMenu);
		const button = screen.getByRole('button');
		const shown = button.textContent?.trim() ?? '';
		expect(shown).toBe(getLocale().toUpperCase());
		const name = button.getAttribute('aria-label') ?? '';
		expect(name.startsWith(shown)).toBe(true);
		expect(name).toContain(LANGUAGE_NAMES[getLocale()]);
	});

	it('loads the page anew in the language taken from it', async () => {
		const reload = vi.fn();
		vi.stubGlobal('location', { ...window.location, reload });
		render(LanguageMenu);
		const other = locales.find((locale) => locale !== getLocale())!;
		await takeFromMenu(screen.getByRole('button'), LANGUAGE_NAMES[other], 'menuitemradio');
		expect(getLocale()).toBe(other);
		expect(reload).toHaveBeenCalledOnce();
	});
});
