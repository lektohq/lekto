import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { shownTooltip, tooltipOf } from '#lib/testing/tooltip.ts';
import ColorPicker from './ColorPicker.svelte';

describe('ColorPicker', () => {
	it('chooses one of twelve colours or none', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: null });
		const radios = screen.getAllByRole('radio');
		expect(radios.length).toBe(13);
		expect(screen.getByRole('radio', { name: m.color_none() }).getAttribute('aria-checked')).toBe(
			'true'
		);
		await user.click(screen.getByRole('radio', { name: m.color_teal() }));
		expect(screen.getByRole('radio', { name: m.color_teal() }).getAttribute('aria-checked')).toBe(
			'true'
		);
		expect(screen.getByRole('radio', { name: m.color_teal() }).getAttribute('style')).toContain(
			'var(--tag-teal)'
		);
	});

	it('hands the focus of "More colours" to the colour picker which takes its place', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'red' });
		screen.getByRole('button', { name: m.color_more() }).focus();
		await user.keyboard('{Enter}');
		await waitFor(() =>
			expect(document.activeElement).toBe(screen.getByLabelText(m.color_own_pick()))
		);
	});

	it('moves the choice with the arrow keys', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'pink' });
		const pink = screen.getByRole('radio', { name: m.color_pink() });
		expect(pink.getAttribute('tabindex')).toBe('0');
		expect(screen.getByRole('radio', { name: m.color_red() }).getAttribute('tabindex')).toBe('-1');
		pink.focus();
		await user.keyboard('{ArrowRight}');
		const none = screen.getByRole('radio', { name: m.color_none() });
		expect(none.getAttribute('aria-checked')).toBe('true');
		expect(document.activeElement).toBe(none);
		await user.keyboard('{ArrowLeft}{ArrowLeft}');
		const chosen = (name: string) =>
			screen.getByRole('radio', { name }).getAttribute('aria-checked') === 'true';
		expect(chosen(m.color_fuchsia())).toBe(true);
		// Down and up as right and left.
		await user.keyboard('{ArrowDown}');
		expect(chosen(m.color_pink())).toBe(true);
		await user.keyboard('{ArrowUp}');
		expect(chosen(m.color_fuchsia())).toBe(true);
	});

	it('names a colour the arrows chose as the pointer comes, and no longer once it left', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'red' });
		const red = screen.getByRole('radio', { name: m.color_red() });
		const orange = screen.getByRole('radio', { name: m.color_orange() });
		await user.click(red);
		await user.keyboard('{ArrowRight}');
		// The arrow's focus opens no tooltip: only one that Tab brought does.
		expect(document.activeElement).toBe(orange);
		expect(shownTooltip()).toBeNull();
		expect(await tooltipOf(user, orange)).toBe(m.color_orange());
		await user.pointer({ target: document.body, coords: { x: 300, y: 300 } });
		await waitFor(() => expect(shownTooltip()).toBeNull());
	});

	it('names the colour that Tab reaches', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'red' });
		await user.tab();
		expect(document.activeElement).toBe(screen.getByRole('radio', { name: m.color_red() }));
		await waitFor(() => expect(shownTooltip()).toBe(m.color_red()));
	});

	it('names the colour its tooltip stands at, not the one the pointer rests on', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'red' });
		const teal = screen.getByRole('radio', { name: m.color_teal() });
		expect(await tooltipOf(user, teal)).toBe(m.color_teal());
		// Tab brings the focus, and the tooltip with it, to the chosen colour ...
		await user.tab();
		expect(document.activeElement).toBe(screen.getByRole('radio', { name: m.color_red() }));
		await waitFor(() => expect(shownTooltip()).toBe(m.color_red()));
		// ... which it keeps naming while the pointer moves on within the other one.
		await user.pointer({ target: teal, coords: { x: 55, y: 52 } });
		expect(shownTooltip()).toBe(m.color_red());
	});

	it('takes an own colour as #rrggbb behind "More colours"', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'red' });
		expect(screen.queryByLabelText(m.color_own_hex())).toBeNull();
		await user.click(screen.getByRole('button', { name: m.color_more() }));
		const hex = screen.getByLabelText(m.color_own_hex()) as HTMLInputElement;
		await user.type(hex, '#12AB3');
		expect(hex.getAttribute('aria-invalid')).toBe('true');
		await user.type(hex, 'f');
		expect(hex.getAttribute('aria-invalid')).not.toBe('true');
		const picker = screen.getByLabelText(m.color_own_pick()) as HTMLInputElement;
		expect(picker.value).toBe('#12ab3f');
		expect(
			screen.getAllByRole('radio').every((radio) => radio.getAttribute('aria-checked') === 'false')
		).toBe(true);
	});

	it('keeps the colour chosen while "More colours" only shows what there is', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: 'teal' });
		await user.click(screen.getByRole('button', { name: m.color_more() }));
		const hex = screen.getByLabelText(m.color_own_hex()) as HTMLInputElement;
		const teal = screen.getByRole('radio', { name: m.color_teal() });
		expect(teal.getAttribute('aria-checked')).toBe('true');
		// Nothing typed yet is nothing wrong.
		expect(hex.value).toBe('');
		expect(hex.getAttribute('aria-invalid')).not.toBe('true');
		await fireEvent.input(screen.getByLabelText(m.color_own_pick()), {
			target: { value: '#336699' }
		});
		expect(teal.getAttribute('aria-checked')).toBe('false');
		expect(hex.value).toBe('#336699');
	});

	it('says of an emptied code that one belongs there, until there is one or a swatch', async () => {
		const user = userEvent.setup();
		const onunreadable = vi.fn();
		render(ColorPicker, { id: 'color', value: '#123456', onunreadable });
		const hex = screen.getByLabelText(m.color_own_hex()) as HTMLInputElement;
		await user.clear(hex);
		expect(hex.getAttribute('aria-invalid')).toBe('true');
		const said = document.getElementById(hex.getAttribute('aria-describedby') ?? '');
		expect(said?.textContent).toBe(m.color_own_invalid({ example: '#b45309' }));
		expect(onunreadable).toHaveBeenLastCalledWith(true);
		await user.type(hex, '654321');
		expect(hex.getAttribute('aria-invalid')).not.toBe('true');
		expect(hex.getAttribute('aria-describedby')).toBeNull();
		expect(onunreadable).toHaveBeenLastCalledWith(false);
		await user.clear(hex);
		expect(onunreadable).toHaveBeenLastCalledWith(true);
		await user.click(screen.getByRole('radio', { name: m.color_none() }));
		expect(onunreadable).toHaveBeenLastCalledWith(false);
	});

	it('closes "More colours" again when a swatch is chosen', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: null });
		await user.click(screen.getByRole('button', { name: m.color_more() }));
		await user.click(screen.getByRole('radio', { name: m.color_teal() }));
		expect(screen.queryByLabelText(m.color_own_hex())).toBeNull();
		expect(screen.getByRole('button', { name: m.color_more() })).toBeTruthy();
	});

	it('shows the colour set from elsewhere, not what was typed before', async () => {
		const { rerender } = render(ColorPicker, { id: 'color', value: '#123456' });
		const hex = screen.getByLabelText(m.color_own_hex()) as HTMLInputElement;
		await fireEvent.input(hex, { target: { value: '#12' } });
		await rerender({ value: '#abcdef' });
		expect(hex.value).toBe('#abcdef');
	});

	it('opens with an own colour shown', () => {
		render(ColorPicker, { id: 'color', value: '#a1b2c3' });
		expect((screen.getByLabelText(m.color_own_hex()) as HTMLInputElement).value).toBe('#a1b2c3');
	});

	it('takes a typed colour with a space around it, and does not mark it', async () => {
		const user = userEvent.setup();
		render(ColorPicker, { id: 'color', value: null });
		await user.click(screen.getByRole('button', { name: m.color_more() }));
		const hex = screen.getByRole('textbox', { name: m.color_own_hex() });
		await fireEvent.input(hex, { target: { value: ' 12ab34 ' } });
		expect((screen.getByLabelText(m.color_own_pick()) as HTMLInputElement).value).toBe('#12ab34');
		expect(screen.getByRole('radio', { name: m.color_none() }).getAttribute('aria-checked')).toBe(
			'false'
		);
		expect(hex.getAttribute('aria-invalid')).not.toBe('true');
		await fireEvent.input(hex, { target: { value: '12ab3' } });
		expect(hex.getAttribute('aria-invalid')).toBe('true');
	});
});
