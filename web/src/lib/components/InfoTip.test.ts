import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { left } from '#lib/testing/layers.ts';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';
import InfoTip from './InfoTip.svelte';

const text = createRawSnippet(() => ({ render: () => '<p>Eingabe 3.923 Token</p>' }));

describe('InfoTip', () => {
	it('opens its box in a layer over the page, not inside its column, and closes it again', async () => {
		const user = userEvent.setup();
		const { container } = render(InfoTip, { label: 'Token', id: 'tip', children: text });
		const button = screen.getByRole('button', { name: 'Token' });
		expect(button.getAttribute('aria-expanded')).toBe('false');
		await user.click(button);
		const box = await screen.findByText('Eingabe 3.923 Token');
		expect(button.getAttribute('aria-expanded')).toBe('true');
		expect(container.contains(box)).toBe(false);
		expect(box.closest('[data-info-tip]')?.id).toBe('tip');
		await user.click(button);
		expect(button.getAttribute('aria-expanded')).toBe('false');
	});

	it('opens by a key, named as its button, and gives the focus back as it closes', async () => {
		const user = userEvent.setup();
		render(InfoTip, { label: 'Token', children: text });
		const button = screen.getByRole('button', { name: 'Token' });
		for (const key of ['{Enter}', ' ']) {
			button.focus();
			await user.keyboard(key);
			// Placed by no layout here, it is hidden from roles.
			const box = await screen.findByRole('dialog', { hidden: true });
			expect(box.getAttribute('aria-label')).toBe('Token');
			await waitFor(() => expect(box.contains(document.activeElement)).toBe(true));
			await user.keyboard('{Escape}');
			await left('dialog');
			expect(document.activeElement).toBe(button);
		}
	});

	it.each(['the mouse', 'a key'])(
		'opened by %s, leaves the focus where a click elsewhere took it',
		async (way) => {
			const user = userEvent.setup();
			const field = document.body.appendChild(document.createElement('input'));
			onTestFinished(() => field.remove());
			render(InfoTip, { label: 'Token', children: text });
			const button = screen.getByRole('button', { name: 'Token' });
			if (way === 'a key') {
				button.focus();
				await user.keyboard('{Enter}');
			} else {
				// It opens under the pointer, and the click keeps it open.
				await user.pointer({ target: document.body, coords: { clientX: 200, clientY: 200 } });
				await user.hover(button);
				await screen.findByRole('dialog', { hidden: true });
				await user.click(button);
			}
			const box = await screen.findByRole('dialog', { hidden: true });
			await waitFor(() => expect(box.contains(document.activeElement)).toBe(way === 'a key'));
			// Beside the box, which has no size here.
			await user.pointer({
				keys: '[MouseLeft]',
				target: field,
				coords: { clientX: 40, clientY: 40 }
			});
			await left('dialog');
			expect(document.activeElement).toBe(field);
		}
	);

	/** The button of a tip on fake time, whether its box is open, and the mouse. */
	async function hovered() {
		await settled(); // the focus the test before left has passed
		fakeTime();
		const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
		render(InfoTip, { label: 'Token', children: text });
		const button = screen.getByRole('button', { name: 'Token' });
		const away = () => user.pointer({ target: document.body, coords: { x: 200, y: 200 } });
		return { user, button, away, open: () => button.getAttribute('aria-expanded') === 'true' };
	}

	it('opens under the mouse, not as a finger passes, and leaves it time to reach the box', async () => {
		const { user, button, away, open } = await hovered();
		await away();
		await fireEvent.pointerEnter(button, { pointerType: 'touch' });
		expect(open()).toBe(false);
		await user.hover(button);
		expect(open()).toBe(true);
		await away();
		await elapse(100);
		await user.hover(await elapseUntil(() => screen.getByRole('dialog', { hidden: true })));
		await elapse(1000);
		expect(open()).toBe(true);
		await away();
		await elapse(200);
		expect(open()).toBe(false);
	});

	it('stays open where it was opened by a click as the mouse goes away', async () => {
		const { user, button, away, open } = await hovered();
		await user.click(button);
		await away();
		await elapse(1000);
		expect(open()).toBe(true);
	});

	it('explains in a form that is off too', async () => {
		const form = document.body.appendChild(document.createElement('fieldset'));
		onTestFinished(() => form.remove());
		form.disabled = true;
		render(InfoTip, { target: form, props: { label: 'Token', children: text } });
		const button = screen.getByRole('button', { name: 'Token' });
		expect(button.matches(':disabled')).toBe(false);
		expect(button.tabIndex).toBe(0);
		await fireEvent.keyDown(button, { key: 'Enter' });
		expect(await screen.findByText('Eingabe 3.923 Token')).toBeTruthy();
	});

	it('takes the space bar for itself, which would scroll the page, and leaves other keys', async () => {
		render(InfoTip, { label: 'Token', children: text });
		const button = screen.getByRole('button', { name: 'Token' });
		const passed: Record<string, boolean> = {};
		for (const key of ['Tab', 'a', ' ']) passed[key] = await fireEvent.keyDown(button, { key });
		expect(passed).toEqual({ Tab: true, a: true, ' ': false });
	});
});
