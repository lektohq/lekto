/**
 * The shortcuts of a single character key without a modifier (`lib/shortcuts.ts`): `/` into
 * the search of the documents, F into the search of the filters (web/DESIGN.md, "Filter bar"),
 * J and K through a list. Such a key acts only where it would do nothing else:
 *
 * - not while one types (a field, a text area, a select, an editable text, also within a shadow
 *   root as the template editor's), but on a box;
 * - not where a handler before took it (`defaultPrevented`), nor for a `keydown` without a key
 *   (a browser's autofill sends one);
 * - not again while the key is held (`repeat`), unless it moves through a list (J, K);
 * - not in a layer over the page (an open dialog or sheet, a list of choices, a menu, or the
 *   trigger of an open one), unless the field it leads to stands in that layer too;
 * - not while the user has the shortcuts of a single character key off (`lib/shortcuts.ts`).
 *
 * Esc, Enter and ⌘↵ (`isNamedShortcut`) act the same way, whether that switch is on or not.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */

import { session } from '#lib/session.svelte.ts';
import { wayOf, type Shortcut } from '#lib/shortcuts.ts';

/** What takes the keys while it is open. */
const LAYERS = '[role="dialog"], [role="alertdialog"], [role="listbox"], [role="menu"]';
const TYPING = ['INPUT', 'TEXTAREA', 'SELECT'];
/** Editable text, also where the browser does not say so by `isContentEditable` (jsdom). */
const EDITABLE =
	'[contenteditable=""], [contenteditable="true"], [contenteditable="plaintext-only"]';
/** Inputs one does not type into: a key on them may be a shortcut (X on a list's box). */
const PRESSED = ['checkbox', 'radio', 'button', 'submit', 'reset'];

/** Whether `event` presses one of the keys of `shortcut`, a shortcut of character keys
 * (`wayOf`), and may act; `field` is where it leads, or null where it leads to nothing shown yet
 * (the collapsed filters). */
export function isShortcut(
	event: KeyboardEvent,
	shortcut: Shortcut,
	field: Element | null = null
): boolean {
	return shortcutWay(event, shortcut, field) >= 0;
}

/** Which of the keys of `shortcut` `event` presses where it may act, by its place in `keys` (the
 * tabs 1 to 6); -1 for none. */
export function shortcutWay(
	event: KeyboardEvent,
	shortcut: Shortcut,
	field: Element | null = null
): number {
	const way = wayOf(event, shortcut);
	return way >= 0 && mayPress(event, field, shortcut.repeats) ? way : -1;
}

/** Whether a character key may act where `event` happened, whichever it is (the list above):
 * what the G of a sequence and the key after it ask (`lib/global-keys.ts`); `repeats` lets it act
 * again while it is held. */
export function mayPress(
	event: KeyboardEvent,
	field: Element | null = null,
	repeats = false
): boolean {
	if (!session.characterKeys) return false;
	if (event.repeat && !repeats) return false;
	return mayAct(event, field);
}

/** Whether `event` presses `shortcut`, one of keys that are no character keys (`enter`,
 * `shift+enter`, `escape`, `mod+enter`), and may act. These act whether the shortcuts of a single
 * key are on or not; ⌘↵ also in a field, where one presses it after typing. */
export function isNamedShortcut(
	event: KeyboardEvent,
	shortcut: Shortcut,
	field: Element | null = null
): boolean {
	const way = wayOf(event, shortcut);
	return way >= 0 && mayAct(event, field, shortcut.keys[way].includes('mod+enter'));
}

/** Whether a key may act where `event` happened (the list above); `whileTyping` lets it act in
 * a field too. */
function mayAct(event: KeyboardEvent, field: Element | null, whileTyping = false): boolean {
	if (event.defaultPrevented) return false;
	if (!whileTyping && typing(event)) return false;
	const target = event.target instanceof Element ? event.target : null;
	if (target !== null && opens(target)) return false;
	// A modal layer holds the keys even where the focus stands outside it (on the page's body).
	const layer = target?.closest(LAYERS) ?? document.querySelector('[aria-modal="true"]');
	return layer === null || (field !== null && layer.contains(field));
}

/** Whether one types where `event` happened: also in a field inside a shadow root (the template
 * editor), whose host is the target the window hears. */
function typing(event: KeyboardEvent): boolean {
	const [first] = event.composedPath();
	const target = first instanceof HTMLElement ? first : event.target;
	if (!(target instanceof HTMLElement)) return false;
	if (target instanceof HTMLInputElement) return !PRESSED.includes(target.type);
	return (
		target.isContentEditable || target.closest(EDITABLE) !== null || TYPING.includes(target.tagName)
	);
}

/** Whether `target` is the trigger of an open list or menu, which keeps the focus while the keys
 * go to its list (a `Select`). */
function opens(target: Element): boolean {
	if (target.getAttribute('aria-expanded') !== 'true') return false;
	const popup = target.getAttribute('aria-haspopup');
	return target.getAttribute('role') === 'combobox' || (popup !== null && popup !== 'false');
}

/** Whether the field a shortcut leads to is drawn: neither it nor what it stands in is taken out
 * (a search the layout hides at this width, the filters' search in a closed sheet). */
export function isShown(element: Element | null): boolean {
	for (let at = element; at; at = at.parentElement) {
		if (getComputedStyle(at).display === 'none') return false;
	}
	return element !== null;
}

/** A `keydown` handler that presses `button` on the key of `shortcut` (⌘↵), as a click would:
 * not while it is disabled or busy (`ui/button`), hidden, under a layer it does not stand in, or
 * from a field of another form (the header's search); once, not again while the key is held. */
export function pressOnKey(shortcut: Shortcut, button: () => HTMLElement | null | undefined) {
	return (event: KeyboardEvent) => {
		if (event.repeat) return;
		const target = button();
		if (!target || !isShown(target)) return;
		if (!isNamedShortcut(event, shortcut, target)) return;
		if (inOtherForm(event, target)) return;
		event.preventDefault();
		target.click();
	};
}

/** Whether `event` happened in a form that `button` does not stand in. */
function inOtherForm(event: KeyboardEvent, button: HTMLElement): boolean {
	const form = event.target instanceof Element ? event.target.closest('form') : null;
	return form !== null && form !== button.closest('form');
}
