/**
 * The shortcuts of a single key without a modifier: `/` into the search of the documents, F into
 * the search of the filters (web/DESIGN.md, "Filter bar"; Tobi, 01.12.2026). Such a key is also a
 * letter one types and a key a list or a menu takes for itself, so it acts only where it would do
 * nothing else:
 *
 * - not while one types (a field, a text area, a select, an editable text);
 * - not where a handler before took it (`defaultPrevented`), nor for a `keydown` without a key
 *   (a browser's autofill sends one);
 * - not in a layer over the page (an open dialog or sheet, a list of choices, a menu, or the
 *   trigger of an open one), unless the field it leads to stands in that layer too: there a
 *   letter picks an entry, and the focus would leave the layer for a field behind it.
 */

/** What takes the keys while it is open. */
const LAYERS = '[role="dialog"], [role="alertdialog"], [role="listbox"], [role="menu"]';
const TYPING = ['INPUT', 'TEXTAREA', 'SELECT'];

/** Whether `event` is the shortcut `key` (lower case) and may act; `field` is where it leads, or
 * null where it leads to nothing shown yet (the collapsed filters). */
export function isShortcut(
	event: KeyboardEvent,
	key: string,
	field: Element | null = null
): boolean {
	if (typeof event.key !== 'string' || event.key.toLowerCase() !== key) return false;
	if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return false;
	const target = event.target instanceof Element ? event.target : null;
	if (
		target instanceof HTMLElement &&
		(target.isContentEditable || TYPING.includes(target.tagName))
	) {
		return false;
	}
	if (target !== null && opens(target)) return false;
	// A modal layer holds the keys even where the focus stands outside it (on the page's body).
	const layer = target?.closest(LAYERS) ?? document.querySelector('[aria-modal="true"]');
	return layer === null || (field !== null && layer.contains(field));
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
