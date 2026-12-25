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

/** Puts the focus on the item of the document `left.id`, which one comes back from; where it is
 * no longer in the list, on the nearest after it in `left.order` (the list as the document knew
 * it), else the nearest before it; on none where none of them stands there. */
export function focusLeft(list: HTMLElement, left: { id: string; order: readonly string[] }): void {
	const shown = new Set(
		[...list.querySelectorAll<HTMLElement>(ITEM)].map((item) => item.dataset.listItem)
	);
	const at = left.order.indexOf(left.id);
	const after = at < 0 ? [] : left.order.slice(at + 1);
	const before = at < 0 ? [] : left.order.slice(0, at).reverse();
	const id = [left.id, ...after, ...before].find((candidate) => shown.has(candidate));
	if (id !== undefined) focusItem(list, id);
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
		for (const [shortcut, by] of [
			[SHORTCUTS.listNext, 1],
			[SHORTCUTS.listPrevious, -1]
		] as const) {
			if (isShortcut(event, shortcut)) {
				const item = stepItem(list, by);
				if (!item) return;
				event.preventDefault();
				focusItem(list, item);
				return;
			}
		}
		const item = itemOf(list, event.target);
		const id = item?.dataset.listItem;
		if (!id) return;
		if (isNamedShortcut(event, SHORTCUTS.listOpenPage)) {
			event.preventDefault();
			actions.open(id);
		} else if (actions.choose && isShortcut(event, SHORTCUTS.listChoose)) {
			event.preventDefault();
			actions.choose(id);
			// Choosing may draw the item anew (its link turns into a box): the focus stays on it.
			// A document may stand in the list several times (the groups of the inbox).
			await tick();
			focusItem(list, item?.isConnected ? item : id);
		} else if (actions.seen && isShortcut(event, SHORTCUTS.inboxSeen)) {
			event.preventDefault();
			actions.seen(id);
		}
	};
}
