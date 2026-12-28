/**
 * A control that is disabled while it has the focus (web/DESIGN.md, "Focus"): the browser would take
 * the focus from it, and the keyboard would stand nowhere. It is held instead until the focus
 * leaves it: it says that it is disabled (`aria-disabled`), does nothing and keeps the focus.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-ui.md`.
 */
import type { Attachment } from 'svelte/attachments';

type Control = HTMLButtonElement | HTMLSelectElement;

/** Whether the control opens a choice: the keys that open it or change it act on it too. */
const picks = (control: Control) =>
	control instanceof HTMLSelectElement ||
	control.getAttribute('role') === 'combobox' ||
	control.hasAttribute('aria-haspopup');

/** Whether the event presses, opens or changes the control. */
function acts(control: Control, event: Event): boolean {
	if (event.type === 'click') return true;
	// The system's own select opens by the press of a mouse button.
	if (!(event instanceof KeyboardEvent)) return control instanceof HTMLSelectElement;
	if (event.ctrlKey || event.metaKey || event.altKey) return false;
	if (event.key === 'Enter' || event.key === ' ') return true;
	return picks(control) && event.key !== 'Tab' && event.key !== 'Escape';
}

/** What holds a control that is off, as if it had the focus. */
const holds = new WeakMap<Element, () => void>();

/** Ready the element for the focus, which it is about to get: a control that is disabled takes
 * none, one of `disabledWhen` is held for it (the button of a dialog whose step disabled it). */
export function readyForFocus(element: Element) {
	holds.get(element)?.();
}

/** The attributes a library gives a control, without its `disabled`: beside `disabledWhen` nothing
 * else names it. Svelte writes all of them anew when one changes, and an undefined `disabled` among
 * them takes away the one set here. */
export function withoutDisabled<T extends { disabled?: unknown }>(props: T): Omit<T, 'disabled'> {
	const own: Partial<T> = { ...props };
	delete own.disabled;
	return own as Omit<T, 'disabled'>;
}

/** `{@attach disabledWhen(off)}` on a control, in the place of `disabled={off}`. While its action
 * runs (`busy`) it is held with the focus and without. */
export function disabledWhen(
	off: boolean | null | undefined,
	busy = false
): Attachment<HTMLButtonElement | HTMLSelectElement> {
	return (control) => {
		const set = (focused: boolean) => {
			control.disabled = Boolean(off) && !focused;
			if (busy || (off && focused)) control.setAttribute('aria-disabled', 'true');
			else control.removeAttribute('aria-disabled');
		};
		// A window that loses the focus leaves it with the control.
		const look = () => set(document.activeElement === control);
		look();
		if (!off && !busy) return;
		holds.set(control, () => set(true));
		const swallow = (event: Event) => {
			if (!acts(control, event)) return;
			event.preventDefault();
			event.stopImmediatePropagation();
		};
		const taken = ['click', 'mousedown', 'keydown'] as const;
		for (const type of taken) control.addEventListener(type, swallow, { capture: true });
		control.addEventListener('blur', look);
		return () => {
			holds.delete(control);
			for (const type of taken) control.removeEventListener(type, swallow, { capture: true });
			control.removeEventListener('blur', look);
		};
	};
}
