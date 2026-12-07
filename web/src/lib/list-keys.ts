/**
 * The keys of a list of documents (`lib/shortcuts.ts`, area "lists"): J and K move the focus
 * from item to item, Shift+Enter opens the focused one as a page (Enter shows it in the Beam, as
 * a click does), X chooses it, M marks it seen. An item is an element with `data-list-item`
 * holding the document's id; it takes the focus on its link, or on its box while one chooses.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { tick } from 'svelte';
import { isNamedShortcut, isShortcut } from '#lib/key-shortcut.ts';
import { SHORTCUTS } from '#lib/shortcuts.ts';

const ITEM = '[data-list-item]';
const FOCUS = 'a[href], input[type="checkbox"]';

export interface ListKeyActions {
	/** The list; its items are found below it. */
	list: () => HTMLElement | null;
	/** Opens the document as a page. */
	open: (id: string) => void;
	/** Chooses the document or lets go of it; the list may draw the item anew. */
	choose?: (id: string) => void;
	/** Marks the document seen. */
	seen?: (id: string) => void;
}

const key = (name: keyof typeof SHORTCUTS) => SHORTCUTS[name].keys[0][0];

/** The item `element` stands in, within `list`. */
function itemOf(list: HTMLElement, element: EventTarget | null): HTMLElement | null {
	if (!(element instanceof Element)) return null;
	const item = element.closest<HTMLElement>(ITEM);
	return item && list.contains(item) ? item : null;
}

/** Puts the focus on the item with `id`, or on `item`, and brings it into view. */
export function focusItem(list: HTMLElement, item: HTMLElement | string): void {
	const element =
		typeof item === 'string'
			? list.querySelector<HTMLElement>(`${ITEM}[data-list-item="${CSS.escape(item)}"]`)
			: item;
	const target = element?.querySelector<HTMLElement>(FOCUS);
	if (!element || !target) return;
	target.focus({ preventScroll: true });
	element.scrollIntoView({ block: 'nearest' });
}

/** The item after (`by` 1) or before (-1) the focused one; without one, the first. */
export function stepItem(list: HTMLElement, by: 1 | -1): HTMLElement | null {
	const items = [...list.querySelectorAll<HTMLElement>(ITEM)];
	if (items.length === 0) return null;
	const current = itemOf(list, document.activeElement);
	const index = current ? items.indexOf(current) + by : 0;
	return items[Math.min(Math.max(index, 0), items.length - 1)];
}

/** A `keydown` handler for the window. */
export function listKeys(actions: ListKeyActions) {
	return async (event: KeyboardEvent) => {
		const list = actions.list();
		if (!list) return;
		for (const [name, by] of [
			['listNext', 1],
			['listPrevious', -1]
		] as const) {
			if (isShortcut(event, key(name))) {
				const item = stepItem(list, by);
				if (!item) return;
				event.preventDefault();
				focusItem(list, item);
				return;
			}
		}
		const id = itemOf(list, event.target)?.dataset.listItem;
		if (!id) return;
		if (isNamedShortcut(event, key('listOpenPage'))) {
			event.preventDefault();
			actions.open(id);
		} else if (actions.choose && isShortcut(event, key('listChoose'))) {
			event.preventDefault();
			actions.choose(id);
			// Choosing may draw the item anew (its link turns into a box): the focus stays on it.
			await tick();
			focusItem(list, id);
		} else if (actions.seen && isShortcut(event, key('inboxSeen'))) {
			event.preventDefault();
			actions.seen(id);
		}
	};
}
