import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import { shownTooltip as shown, sized } from '#lib/testing/tooltip.ts';
import CutText from './CutText.svelte';

afterEach(cleanup);

const NAME = 'Muster Versicherung Aktiengesellschaft';

describe('a text that may be cut off (no native title, Tobi 04.12.2026)', () => {
	it('shows itself in full as the app tooltip where it is cut off', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, id: 'contact', class: 'truncate' });
		const text = screen.getByText(NAME);
		expect(text.id).toBe('contact');
		expect(text.className).toBe('truncate');
		expect(text.hasAttribute('title')).toBe(false);
		sized(text, 400, 120);
		await user.hover(text);
		expect(text.hasAttribute('data-disabled')).toBe(false);
		await waitFor(() => expect(shown()).toBe(NAME));
	});

	it('shows no tooltip where all of it is to read', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, class: 'truncate' });
		const text = screen.getByText(NAME);
		sized(text, 120, 120);
		await user.hover(text);
		// The trigger is off as the pointer comes: nothing opens, after no delay either.
		expect(text.hasAttribute('data-disabled')).toBe(true);
		expect(shown()).toBeNull();
	});

	it('counts the lines that wrap, not the height of one line', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, class: 'line-clamp-2' });
		const text = screen.getByText(NAME);
		sized(text, 120, 120);
		Object.defineProperty(text, 'scrollHeight', { configurable: true, value: 60 });
		Object.defineProperty(text, 'clientHeight', { configurable: true, value: 40 });
		await user.hover(text);
		expect(text.hasAttribute('data-disabled')).toBe(false);
		// One line (`truncate`) a pixel higher than its box, for a descender, is not cut off.
		await user.unhover(text);
		text.style.whiteSpace = 'nowrap';
		Object.defineProperty(text, 'scrollHeight', { configurable: true, value: 21 });
		Object.defineProperty(text, 'clientHeight', { configurable: true, value: 20 });
		await user.hover(text);
		expect(text.hasAttribute('data-disabled')).toBe(true);
	});

	it('stays out of the tab order, as text', async () => {
		render(CutText, { text: NAME });
		const text = screen.getByText(NAME);
		expect(text.hasAttribute('tabindex')).toBe(false);
		expect(text.hasAttribute('disabled')).toBe(false);
		const user = userEvent.setup();
		await user.tab();
		expect(document.activeElement).toBe(document.body);
	});
});
