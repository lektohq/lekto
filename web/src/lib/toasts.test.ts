import { fireEvent, render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it } from 'vitest';
import PhoneSheet from '#lib/components/PhoneSheet.svelte';
import ShortcutsDialog from '#lib/components/ShortcutsDialog.svelte';
import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';
import { inToast, TOAST_CLASS, TOAST_CLOSE_CLASS } from './toasts.ts';

afterEach(() => document.body.replaceChildren());

describe('toasts above a layer', () => {
	it('knows a tap on a toast from one on the page', () => {
		document.body.innerHTML =
			'<main><button id="page">x</button></main>' +
			'<section><ol data-sonner-toaster><li data-sonner-toast><button id="toast">y</button></li></ol></section>';
		expect(inToast(document.getElementById('toast'))).toBe(true);
		expect(inToast(document.getElementById('page'))).toBe(false);
		expect(inToast(null)).toBe(false);
		expect(inToast(document)).toBe(false);
	});

	const some = createRawSnippet(() => ({ render: () => '<span>x</span>' }));

	it.each([
		[
			'a dialog',
			() => {
				shortcutsDialog.open = true;
				render(ShortcutsDialog);
			}
		],
		[
			'a sheet',
			() => render(PhoneSheet, { open: true, title: 'Filter', close: some, children: some })
		]
	])('keep %s open when they are tapped, unlike the page behind it', async (_, show) => {
		fakeTime();
		show();
		const layer = await elapseUntil(() => screen.getByRole('dialog'));
		document.body.insertAdjacentHTML(
			'beforeend',
			'<ol data-sonner-toaster><li id="toast">Gespeichert.</li></ol>'
		);
		const tap = (target: Element) =>
			fireEvent.pointerDown(target, { button: 0, pointerType: 'mouse', clientX: 5, clientY: 5 });
		await tap(document.getElementById('toast')!);
		await elapse(1000);
		expect(layer.getAttribute('data-state')).toBe('open');
		await tap(document.querySelector('[data-slot$="-overlay"]')!);
		await elapseUntil(() => expect(layer.isConnected).toBe(false));
	});

	it('lets a toast take the pointer an open layer took from the page', () => {
		expect(TOAST_CLASS.split(' ')).toContain('pointer-events-auto');
	});

	it('gives the ✕ of a toast a hit area, a finger wide on a phone', () => {
		// 20 px as drawn: 2 px around it make 24.
		expect(TOAST_CLOSE_CLASS.split(' ')).toEqual(
			expect.arrayContaining(['after:absolute', 'after:-inset-0.5', 'max-sm:hit-area'])
		);
	});
});
