/**
 * Where a shortcut is shown in place (web/DESIGN.md, "Keyboard shortcuts"): only where it acts
 * now (`acts`), and only with a keyboard, not on a device one touches.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { acts, ariaKeys, type Shortcut } from '#lib/shortcuts.ts';
import { coarsePointer } from '#lib/touch.svelte.ts';

/** Whether the hint of `shortcut` is shown. */
export function hinted(shortcut: Shortcut | undefined): shortcut is Shortcut {
	return shortcut !== undefined && !coarsePointer.current && acts(shortcut);
}

/** The `aria-keyshortcuts` of an element that `shortcut` presses, while it is shown. */
export function keyshortcuts(shortcut: Shortcut | undefined): string | undefined {
	return hinted(shortcut) ? ariaKeys(shortcut) : undefined;
}
