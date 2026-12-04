import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import { shownTooltip as shown, sized, tooltipOf } from '#lib/testing/tooltip.ts';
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

	it('is cut off by less than a pixel too, where the browser draws the ellipsis', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, class: 'truncate' });
		const text = screen.getByText(NAME);
		// In whole pixels, as `scrollWidth` and `clientWidth` tell them, both are 171.
		sized(text, 171.2, 171.17);
		expect(text.scrollWidth).toBe(text.clientWidth);
		expect(await tooltipOf(user, text)).toBe(NAME);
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

	it('goes as the pointer leaves: the tooltip knows the text it stands at', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, class: 'truncate' });
		const text = screen.getByText(NAME);
		sized(text, 400, 120);
		expect(await tooltipOf(user, text)).toBe(NAME);
		// A tooltip that never learned its element opens too, but stands nowhere and stays.
		await user.pointer({ target: document.body, coords: { x: 300, y: 300 } });
		await waitFor(() => expect(shown()).toBeNull());
	});

	it('stays out of the tab order, as text, also where it is cut off', async () => {
		const user = userEvent.setup();
		render(CutText, { text: NAME, class: 'truncate' });
		const text = screen.getByText(NAME);
		// Cut off, so its tooltip is on: one that is off drops the tab stop by itself.
		sized(text, 400, 120);
		expect(await tooltipOf(user, text)).toBe(NAME);
		for (const control of ['tabindex', 'disabled', 'type']) {
			expect(text.hasAttribute(control)).toBe(false);
		}
		await user.tab();
		expect(document.activeElement).toBe(document.body);
	});
});
