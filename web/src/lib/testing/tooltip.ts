import { waitFor } from '@testing-library/svelte';
import type { UserEvent } from '@testing-library/user-event';
import { expect } from 'vitest';

/** The text of the app tooltip that shows, else null. */
export function shownTooltip(): string | null {
	const box = document.querySelector('[data-slot="tooltip-content"]:not([data-state="closed"])');
	return box?.textContent?.trim() ?? null;
}

/** The app tooltip `element` opens for a pointer that comes from elsewhere: one resting where it
 * clicked opens none (web/DESIGN.md, "Help and tooltips"), and user-event clicks and hovers at
 * the same place in jsdom. Elsewhere is its dialog where it stands in one: a modal dialog takes
 * the pointer from the body. */
export async function tooltipOf(user: UserEvent, element: Element): Promise<string> {
	const away = element.closest('[role="dialog"]') ?? document.body;
	await user.pointer({ target: away, coords: { x: 200, y: 200 } });
	await user.pointer({ target: element, coords: { x: 50, y: 50 } });
	let text: string | null = null;
	await waitFor(() => {
		text = shownTooltip();
		expect(text).not.toBeNull();
	});
	return text ?? '';
}

/** The width of the text of each element `sized` laid out, as a range over it tells it. */
const texts = new WeakMap<Node, number>();
const unsized = Range.prototype.getBoundingClientRect;
Range.prototype.getBoundingClientRect = function (this: Range): DOMRect {
	const width = texts.get(this.commonAncestorContainer);
	return width === undefined ? unsized.call(this) : new DOMRect(0, 0, width, 0);
};

/** `node` with `scroll` pixels of text in `client` pixels of room (jsdom lays out nothing): a
 * `CutText` with `scroll` above `client` is cut off. As a browser tells the widths: those of the
 * element in whole pixels, those of its box and of a range over its text in fractions. */
export function sized(node: HTMLElement, scroll: number, client: number) {
	Object.defineProperty(node, 'scrollWidth', { configurable: true, value: Math.round(scroll) });
	Object.defineProperty(node, 'clientWidth', { configurable: true, value: Math.round(client) });
	node.getBoundingClientRect = () => new DOMRect(0, 0, client, 0);
	texts.set(node, scroll);
}
