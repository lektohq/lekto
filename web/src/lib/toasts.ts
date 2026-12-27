/**
 * Toasts above a dialog or a sheet (web/DESIGN.md, "Alerts"): a toast takes the pointer back from
 * an open layer (`TOAST_CLASS`), and a tap on it is none on the page behind the layer (`keepOnToast`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */

/** The class of every toast: reachable above an open layer. */
export const TOAST_CLASS = 'pointer-events-auto';

/** The ✕ of a toast, 20 px as svelte-sonner draws it: reachable as every target, 24 px with
 * a mouse and a finger's 44 px on a phone ("Touch targets"). */
export const TOAST_CLOSE_CLASS = 'after:absolute after:-inset-0.5 max-sm:hit-area';

/** A button of a toast ("Rückgängig", "Details", "Papierkorb"), 24 px as svelte-sonner draws it: a
 * finger's 44 px on a phone ("Touch targets"). */
export const TOAST_ACTION_CLASS = 'relative max-sm:hit-area';

/** Whether `target` lies in a toast. */
export function inToast(target: EventTarget | null): boolean {
	return target instanceof Element && target.closest('[data-sonner-toaster]') !== null;
}

/** What a layer does with a click beside it: a tap on a toast above is none on the page behind, the
 * layer stays; for any other `outside` decides. */
export function keepOnToast<E extends Event>(outside?: (event: E) => void): (event: E) => void {
	return (event) => {
		if (inToast(event.target)) event.preventDefault();
		else outside?.(event);
	};
}
