// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.

/** The nearest element around `node`, up to `within`, that has more to show above or below than it
 * shows; null where nothing scrolls. */
export function scrollerOf(node: Element, within: Element | null = null): HTMLElement | null {
	for (let at = node.parentElement; at; at = at.parentElement) {
		const scrolls = ['auto', 'scroll'].includes(getComputedStyle(at).overflowY);
		if (scrolls && at.scrollHeight > at.clientHeight + 1) return at;
		if (at === within) return null;
	}
	return null;
}
