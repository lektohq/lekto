import { untrack } from 'svelte';

/**
 * Forget what was typed into a dialog once it closes, whichever way: after its step as after
 * "Abbrechen", Escape or the X. For a secret the dialog asks for (the current password, a code
 * from the authenticator; web/DESIGN.md, "Settings"). Call it while the dialog's component is set
 * up, like `$effect`.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
export function forgetOnClose(open: () => boolean, forget: () => void): void {
	$effect(() => {
		if (!open()) untrack(forget);
	});
}
