import { untrack } from 'svelte';

/**
 * Forget what was typed into a dialog once it closes, whichever way: after its step as after
 * "Abbrechen", Escape or the X. For a secret the dialog asks for (the current password, a code
 * from the authenticator), which must not wait in memory for the next time it opens
 * (web/DESIGN.md, "Settings"); clearing it only as the dialog opens again would keep it until
 * then. Call it while the dialog's component is set up, like `$effect`.
 */
export function forgetOnClose(open: () => boolean, forget: () => void): void {
	$effect(() => {
		if (!open()) untrack(forget);
	});
}
