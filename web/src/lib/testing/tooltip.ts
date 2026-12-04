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

/** `node` as wide as `scroll` pixels of text in `client` pixels of room (jsdom lays out nothing):
 * a `CutText` with `scroll` above `client` is cut off. */
export function sized(node: HTMLElement, scroll: number, client: number) {
	Object.defineProperty(node, 'scrollWidth', { configurable: true, value: scroll });
	Object.defineProperty(node, 'clientWidth', { configurable: true, value: client });
}
