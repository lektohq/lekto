import { render, screen, waitFor } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PhoneSheet from './PhoneSheet.svelte';
import { elapse, fakeTime } from '#lib/testing/time.ts';
import { left } from '#lib/testing/layers.ts';

const close = createRawSnippet(() => ({
	render: () => '<button type="button">Schließen</button>'
}));
const children = createRawSnippet(() => ({ render: () => '<p>Was es anbietet</p>' }));

function sheet(fit = false) {
	const onOpenChange = vi.fn();
	const { rerender } = render(PhoneSheet, {
		open: true,
		title: 'Kontakt wählen',
		fit,
		onOpenChange,
		close,
		children
	});
	const dialog = screen.getByRole('dialog', { name: 'Kontakt wählen' });
	// The handle and the title row: what a finger pulls.
	const head = dialog.querySelector('[role="presentation"]') as HTMLElement;
	return { onOpenChange, dialog, head, rerender };
}

/** A pull of the head by `distance` px, `ms` long: the clock moves between the events. The first
 * finger lets go at its end, unless told otherwise. */
function pull(
	target: Element,
	distance: number,
	ms = 400,
	{ isPrimary = true, end = 'pointerup' } = {}
) {
	const fire = (type: string, y: number) =>
		target.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary, clientY: y }));
	fire('pointerdown', 100);
	vi.advanceTimersByTime(ms / 2);
	fire('pointermove', 100 + distance / 2);
	vi.advanceTimersByTime(ms / 2);
	fire('pointermove', 100 + distance);
	fire(end, 100 + distance);
}

// Time as events see it is faked; timers run, so that the sheet can leave.
beforeEach(() => vi.useFakeTimers({ toFake: ['Date', 'performance'] }));

describe('PhoneSheet', () => {
	it('stands 85 % high whatever it shows', () => {
		const { dialog } = sheet();
		const classes = dialog.className.split(' ');
		expect(classes).toContain('data-[side=bottom]:h-[85dvh]');
		expect(classes).not.toContain('data-[side=bottom]:h-auto');
	});

	it('stands only as high as its content needs, up to 85 %, where it fits', () => {
		const { dialog } = sheet(true);
		const classes = dialog.className.split(' ');
		expect(classes).toContain('max-h-[85dvh]');
		expect(classes).not.toContain('data-[side=bottom]:h-[85dvh]');
	});

	it.each([
		['takes the whole of a low window', false],
		['may take the whole of a low window where it fits', true]
	])('%s', (_name, fit) => {
		const classes = sheet(fit).dialog.className.split(' ');
		expect(classes).toContain('low:max-h-dvh');
		expect(classes.includes('low:data-[side=bottom]:h-dvh')).toBe(!fit);
	});

	it('takes the focus itself when it opens: no field, and not left behind it', async () => {
		const field = createRawSnippet(() => ({ render: () => '<input aria-label="Suche" />' }));
		const opener = document.createElement('button');
		document.body.append(opener);
		opener.focus();
		render(PhoneSheet, { open: true, title: 'Kontakt wählen', close, children: field });
		const dialog = screen.getByRole('dialog', { name: 'Kontakt wählen' });
		await waitFor(() => expect(document.activeElement).toBe(dialog));
		// Not the field.
		expect(document.activeElement).not.toBe(screen.getByLabelText('Suche'));
		expect(dialog.getAttribute('tabindex')).toBe('-1');
		opener.remove();
	});

	it('closes when its head is pulled down far enough', async () => {
		const { onOpenChange, dialog, head } = sheet();
		pull(head, 160);
		// It slides out on its own; the closing animation is off.
		await waitFor(() => expect(dialog.getAttribute('style')).toContain('animation: none'));
		await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
		await left('dialog');
	});

	it('closes when flicked down, however short', async () => {
		const { onOpenChange, head } = sheet();
		pull(head, 40, 40);
		await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
	});

	it('stands in its place again when it opens after a pull', async () => {
		// As high as it slides out.
		vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(600);
		const { dialog, head, rerender } = sheet();
		pull(head, 160);
		await waitFor(() => expect(dialog.style.transform).toBe('translateY(600px)'));
		await left('dialog');
		await rerender({ open: false });
		await rerender({ open: true });
		expect(screen.getByRole('dialog').getAttribute('style') ?? '').not.toContain('transform');
	});

	it.each([
		['let go', 'pointerup'],
		['taken over by the browser', 'pointercancel']
	])('springs back from a short, slow pull, %s', async (_, end) => {
		fakeTime();
		const { onOpenChange, dialog, head } = sheet();
		pull(head, 40, 800, { end });
		await elapse(1000);
		expect(onOpenChange).not.toHaveBeenCalled();
		expect(dialog.style.transform).toBe('');
		expect(screen.getByRole('dialog')).toBe(dialog);
	});

	it('follows one finger, not a second one', async () => {
		fakeTime();
		const { onOpenChange, dialog, head } = sheet();
		pull(head, 160, 400, { isPrimary: false });
		await elapse(1000);
		expect(onOpenChange).not.toHaveBeenCalled();
		expect(dialog.style.transform).toBe('');
	});

	it('leaves a tap on its close button to the button', async () => {
		fakeTime();
		const { onOpenChange } = sheet();
		pull(screen.getByRole('button', { name: 'Schließen' }), 160);
		await elapse(1000);
		expect(onOpenChange).not.toHaveBeenCalled();
	});
});
